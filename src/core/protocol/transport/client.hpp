#pragma once

#ifndef CLIENT_HPP_NEROSHOP
#define CLIENT_HPP_NEROSHOP

#include "../../network/socket_compat.hpp"

#if defined(NEROSHOP_USE_LIBZMQ)
#include <zmq.h>
#endif

#if defined(NEROSHOP_USE_LIBUV)
#include <uv.h>
#endif

#include <atomic>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <map>
#include <string>
#include <utility> // std::pair
#include <memory> // std::unique_ptr
#include <mutex>
#include <vector>

namespace neroshop {

enum class SocketType {
    Socket_TCP = 1,//SOCK_STREAM,
    Socket_UDP = 2,//SOCK_DGRAM,
};

// An IPC message is a serialized DhtMessage: a oneof, so always exactly one length-delimited field.
// That gives its size without adding anything to the wire format.
// Returns 0 if more bytes are needed to tell, or SIZE_MAX if the data is not a DhtMessage.
inline size_t get_message_size(const std::vector<uint8_t>& data) {
    if(data.empty()) return 0;
    if(data[0] != 0x0A && data[0] != 0x12 && data[0] != 0x1A) return SIZE_MAX; // query, response, error
    uint64_t length = 0;
    for(size_t i = 1; i < data.size() && i <= 4; i++) { // 4 bytes: lengths below 256 MB
        length |= static_cast<uint64_t>(data[i] & 0x7F) << (7 * (i - 1));
        if(!(data[i] & 0x80)) return i + 1 + length;
    }
    return (data.size() > 4) ? SIZE_MAX : 0;
}

// Transport failures in priority order between GUI updates. An error reply
// still counts as a reply. The caller decides how to handle its contents.
enum class RequestFailure { None, ReadFailed, WriteNotSent, WriteUnconfirmed };

class Client {
public:
    Client();
    Client(sockets::Handle sockfd, struct sockaddr_in client_addr);
	Client(std::string address, uint16_t port);
	~Client();
	void create(); // creates a new socket
	bool connect(uint16_t port, std::string address = "0.0.0.0");
	void write(const std::string& text);
	std::string read();
	bool send(const std::vector<uint8_t>& message); // true only after sending the entire frame
	void send_to(const std::vector<uint8_t>& message, const struct sockaddr_in& addr); // udp
    ssize_t receive(std::vector<uint8_t>& message, int timeout_ms = 5000); // tcp // one whole message
    ssize_t receive_from(std::vector<uint8_t>& message, const struct sockaddr_in& addr); // udp
	// Interactions with the DHT node, which only exists on the client side via IPC server
	void put(const std::string& key, const std::string& value, std::vector<uint8_t>& response);
	void put(const std::string& key, const std::string& value, std::vector<uint8_t>& response, int timeout_ms); // the same again after a timeout goes on waiting for the first answer
	void get(const std::string& key, std::vector<uint8_t>& response);
	std::string take_late_value(const std::string& key); // an answer to get() that came after the timeout, once. Only for values that never change
	void get(const std::string& key, std::vector<uint8_t>& response, int timeout_ms); // for background threads, which can wait until the whole network has been asked
	void get_local(const std::string& key, std::vector<uint8_t>& response); // only what our own node has, so the answer is immediate
	void set(const std::string& key, const std::string& value, std::vector<uint8_t>& response);
	void remove(const std::string& key, std::vector<uint8_t>& response);
	void clear(std::vector<uint8_t>& response);
	void close(); // kills socket
	void shutdown(); // shuts down connection (disconnects from server)
    void disconnect(); // breaks connection to server then closes the client socket // combination of shutdown() and close()
    bool reconnect(uint16_t port, std::string address = "0.0.0.0"); // closes socket then connects again
    static Client * get_main_client();
    bool is_connected() const;
    bool check_connection(); // Check an idle connection without consuming a reply
    bool ping();
    // Send one serialized request and match its answer. Never retry on another socket.
    RequestFailure exchange(const std::string& method, const std::vector<uint8_t>& query,
                            const std::string& tid, std::vector<uint8_t>& reply,
                            int busy_timeout_ms, int timeout_ms,
                            const std::vector<std::pair<std::string, std::string>>* args = nullptr);
    void take_connection(Client& verified);
    RequestFailure take_request_failure() { return pending_failure.exchange(RequestFailure::None); }
    
    sockets::Handle get_socket() const;
    int get_max_buffer_recv_size() const;

private:
	sockets::Handle sockfd;
	struct sockaddr_in addr;
	struct sockaddr_in6 addr6;
	SocketType socket_type;
	std::mutex mutex; // one request and its answer at a time
	std::vector<uint8_t> inbox; // received bytes that are not yet a whole message
	std::atomic<uint64_t> last_tid{0};
	bool awaiting_reply = false; // a request timed out and its answer is still to come
	std::string pending_tid;
    std::string last_method; // of the request that awaiting_reply is about
	std::vector<std::pair<std::string, std::string>> last_args;
	std::map<std::string, std::string> late_values; // key -> value
	void keep_late_value(const std::string& key, const std::vector<uint8_t>& response);
	std::atomic<bool> connection_lost{true};
    std::atomic<RequestFailure> pending_failure{RequestFailure::None};
    std::atomic<uint64_t> generation{0};
    mutable std::mutex descriptor_mutex; // shutdown can interrupt a blocked request
    void close_locked();
	// Sends a query and waits for the answer to that query; reply is left empty otherwise
    RequestFailure request(const std::string& method,
                           const std::vector<std::pair<std::string, std::string>>& args,
                           std::vector<uint8_t>& reply, int busy_timeout_ms, int timeout_ms = 5000);
    RequestFailure fail_request(const std::string& method, bool sent);
	friend class Server;
};
}
#endif
