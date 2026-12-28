#include "client.hpp"

#include "../../tools/logger.hpp"
#include "../../database/write_status.hpp"
#include "../../version.hpp" // NEROSHOP_DHT_VERSION
#include "../rpc/protobuf.hpp"

#include <cstring> // memset
#include <cassert>

namespace neroshop {

Client::Client() : sockfd(-1), socket_type(SocketType::Socket_TCP) {
}

//-----------------------------------------------------------------------------

Client::Client(sockets::Handle sockfd, struct sockaddr_in client_addr) : socket_type(SocketType::Socket_TCP) {
    this->sockfd = sockfd;
    this->addr = client_addr;
    connection_lost = sockfd < 0;
#ifdef SO_NOSIGPIPE
    int one = 1;
    if (sockfd >= 0) setsockopt(sockfd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
#endif
}

//-----------------------------------------------------------------------------

Client::~Client() {
    disconnect();
}

void Client::create() {
    std::lock_guard<std::mutex> guard(descriptor_mutex);
    if (sockfd >= 0) return;
    sockfd = sockets::socket(AF_INET, SOCK_STREAM, 0);
    if (sockfd < 0) return;
#ifdef SO_NOSIGPIPE
    int one = 1;
    setsockopt(sockfd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof(one));
#endif
    timeval timeout{5, 0};
    sockets::setsockopt(sockfd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
    sockets::setsockopt(sockfd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
}

// Bound the wait even if a listener has stopped accepting connections.
static bool connect_socket(sockets::Handle fd, const addrinfo& endpoint) {
#ifdef _WIN32
    if (sockets::set_nonblocking(fd, true) < 0) return false;
#else
    const int flags = fcntl(fd, F_GETFL, 0);
    if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) return false;
#endif
    if (sockets::connect(fd, endpoint.ai_addr, endpoint.ai_addrlen) < 0) {
        if (errno != EINPROGRESS) return false;
        if (sockets::wait(fd, POLLOUT, 500) <= 0) return false;
        int error = 0;
        socklen_t size = sizeof(error);
        if (sockets::getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) < 0 || error) return false;
    }
#ifdef _WIN32
    return sockets::set_nonblocking(fd, false) == 0;
#else
    return fcntl(fd, F_SETFL, flags) == 0;
#endif
}

bool Client::connect(uint16_t port, std::string address) {
    disconnect();
    std::lock_guard<std::mutex> lock(mutex);
    addrinfo hints{};
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    addrinfo* result = nullptr;
    if (getaddrinfo(address.c_str(), std::to_string(port).c_str(), &hints, &result)) return false;
    for (auto* p = result; p; p = p->ai_next) {
        create();
        if (sockfd >= 0 && connect_socket(sockfd, *p)) {
            connection_lost = false;
            break;
        }
        close_locked(); // A failed connect also needs a new socket
    }
    freeaddrinfo(result);
    return is_connected();
}

void Client::take_connection(Client& verified) {
    // The caller owns the candidate exclusively. Only publish it after ping.
    std::lock_guard<std::mutex> lock(mutex);
    close_locked();
    std::lock_guard<std::mutex> guard(descriptor_mutex);
    sockfd = std::exchange(verified.sockfd, -1);
    verified.connection_lost = true;
    ++last_tid; // The handshake has already used a transaction ID on this socket
    connection_lost = sockfd < 0;
}

bool Client::check_connection() {
    std::unique_lock<std::mutex> lock(mutex, std::try_to_lock);
    if (!lock || connection_lost) return is_connected();
#ifdef _WIN32
    WSAPOLLFD pfd{static_cast<SOCKET>(sockfd), POLLIN, 0};
    const int ready = sockets::result(::WSAPoll(&pfd, 1, 0));
    constexpr int flags = MSG_PEEK;
#else
    pollfd pfd{sockfd, POLLIN, 0};
#ifdef POLLRDHUP
    pfd.events |= POLLRDHUP;
#endif
    const int ready = ::poll(&pfd, 1, 0);
    constexpr int flags = MSG_PEEK | MSG_DONTWAIT;
#endif
    if (ready > 0) {
        char byte;
        if (pfd.revents & ~POLLIN) connection_lost = true;
        else {
            auto n = sockets::recv(sockfd, &byte, 1, flags);
            if (n == 0 || (n < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR))
                connection_lost = true;
        }
    }
    return is_connected();
}

//-----------------------------------------------------------------------------

void Client::write(const std::string& text) {
    #if (defined(__gnu_linux__) || defined(_WIN32)) && defined(NEROSHOP_USE_SYSTEM_SOCKETS)
	ssize_t write_result = sockets::write(sockfd, text.c_str(), text.length());
	if(write_result < 0) { // -1 = error
		std::cerr << "Could not write to server" << std::endl;
	}    
    #endif
}

//-----------------------------------------------------------------------------

std::string Client::read()
{
    #if (defined(__gnu_linux__) || defined(_WIN32)) && defined(NEROSHOP_USE_SYSTEM_SOCKETS)
    char buffer[1024];
	memset(buffer, 0, 1024); // clear buffer (fills buffer with 0's) before reading into buffer//bzero(buffer, 1024); // bzero is deprecated
	ssize_t read_result = sockets::read(sockfd, buffer, 1023);
	if(read_result < 0) {
		std::cerr << "Could not read from server" << std::endl;	
	}
	return static_cast<std::string>(buffer);    
    #endif
    return "";
}

//-----------------------------------------------------------------------------

bool Client::send(const std::vector<uint8_t>& message) {
    assert(socket_type == SocketType::Socket_TCP && "Socket is not TCP");
    // ::send - instead of sending to a specific destination like sendto, send on SOCK_STREAM (TCP) socket sends the data to the connected socket, and returns the number of bytes sent.
    int flags = 0;
    #ifdef MSG_NOSIGNAL
    flags = MSG_NOSIGNAL; // report a closed connection as an error instead of dying from SIGPIPE
    #endif
    size_t total_sent = 0;
    while (total_sent < message.size()) {
        ssize_t sent_bytes = sockets::send(sockfd, message.data() + total_sent, message.size() - total_sent, flags);
        if (sent_bytes <= 0) {
            if (sent_bytes < 0 && errno == EINTR) continue;
            perror("send");
            connection_lost = true;
            return false;
        }
        total_sent += sent_bytes;
    }
    return total_sent != 0;
}

//-----------------------------------------------------------------------------

void Client::send_to(const std::vector<uint8_t>& message, const struct sockaddr_in& dest_addr) {
    assert(socket_type == SocketType::Socket_UDP && "Socket is not UDP");
    // ::sendto()
    ssize_t sent_bytes = sockets::sendto(sockfd, message.data(), message.size(), 0, (struct sockaddr*)&dest_addr, sizeof(dest_addr));
    if (sent_bytes < 0) {
        perror("sendto");
    }    
}

//-----------------------------------------------------------------------------

ssize_t Client::receive(std::vector<uint8_t>& message, int timeout_ms) {
    assert(socket_type == SocketType::Socket_TCP && "Socket is not TCP");

    message.clear(); // clear the message vector before receiving new data
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
    std::vector<uint8_t> buffer(4096);
    // keep reading from the socket until the entire message is received
    while (!connection_lost) {
        size_t size = get_message_size(inbox);
        if (size == SIZE_MAX) {
            neroshop::log_error("Client::receive: invalid data from server");
            connection_lost = true;
            break;
        }
        if (size != 0 && inbox.size() >= size) {
            message.assign(inbox.begin(), inbox.begin() + size);
            inbox.erase(inbox.begin(), inbox.begin() + size); // what follows belongs to the next message
            return size;
        }
        auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now()).count();
        if (timeout_ms > 0 && remaining < 0) break;
        int ready = sockets::wait(sockfd, POLLIN, (remaining > 0) ? static_cast<int>(remaining) : 0);
        if (ready < 0 && errno == EINTR) continue;
        if (ready < 0) connection_lost = true;
        if (ready <= 0) break; // timed out: a partial message stays in the inbox
        ssize_t recv_bytes = sockets::recv(sockfd, buffer.data(), buffer.size(), 0);
        if (recv_bytes <= 0) {
            if (recv_bytes < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)) continue;
            neroshop::log_error("Client::receive: connection to server lost");
            connection_lost = true;
            break;
        }
        inbox.insert(inbox.end(), buffer.begin(), buffer.begin() + recv_bytes);
    }
    return -1;
}

//-----------------------------------------------------------------------------

ssize_t Client::receive_from(std::vector<uint8_t>& message, const struct sockaddr_in& addr) {
    assert(socket_type == SocketType::Socket_UDP && "Socket is not UDP");
    
    const int BUFFER_SIZE = 4096;
    
    std::vector<uint8_t> buffer(BUFFER_SIZE);
    // addr must be constructed first before passing as arg
    socklen_t addr_len = static_cast<socklen_t>(sizeof(addr));
    ssize_t recv_bytes = sockets::recvfrom(sockfd, buffer.data(), BUFFER_SIZE, 0, (struct sockaddr*)&addr, &addr_len);
    if (recv_bytes == -1) {
        perror("recvfrom");
        return recv_bytes;
    }
    if (recv_bytes > 0) {
        message.assign(buffer.data(), buffer.data() + recv_bytes);
    }
    return recv_bytes;
}

//-----------------------------------------------------------------------------

RequestFailure Client::fail_request(const std::string& method, bool sent) {
    const auto failure = (method == "get" || method == "ping") ? RequestFailure::ReadFailed
        : sent ? RequestFailure::WriteUnconfirmed : RequestFailure::WriteNotSent;
    // A later failed read must not hide a write that may have gone through.
    auto pending = pending_failure.load();
    while (pending < failure && !pending_failure.compare_exchange_weak(pending, failure)) {}
    return failure;
}

RequestFailure Client::request(const std::string& method,
                               const std::vector<std::pair<std::string, std::string>>& args,
                               std::vector<uint8_t>& reply, int busy_timeout_ms, int timeout_ms) {
    reply.clear();
    #if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::Query query;
    query.set_version(NEROSHOP_DHT_VERSION);
    query.set_query(method);
    query.set_tid(std::to_string(++last_tid));
    for (const auto& [name, value] : args) {
        (*query.mutable_args())[name] = value;
    }

    neroshop::DhtMessage msg;
    *msg.mutable_query() = query;

    // Serialize to bytes
    std::vector<uint8_t> packed_data(msg.ByteSizeLong());
    if (!msg.SerializeToArray(packed_data.data(), packed_data.size())) return fail_request(method, false);

    return exchange(method, packed_data, query.tid(), reply, busy_timeout_ms, timeout_ms, &args);
    #else
    return fail_request(method, false);
    #endif
}

RequestFailure Client::exchange(const std::string& method, const std::vector<uint8_t>& packed_data,
                                const std::string& tid, std::vector<uint8_t>& reply,
                                int busy_timeout_ms, int timeout_ms,
                                const std::vector<std::pair<std::string, std::string>>* args) {
    reply.clear();
    const auto session = generation.load();
    if (connection_lost) return fail_request(method, false);
    std::lock_guard<std::mutex> lock(mutex);
    if (connection_lost || session != generation) return fail_request(method, false);

    std::vector<uint8_t> response;
    // Never have two requests in flight: an older daemon reads two that are queued as one.
    // A retry on this connection waits for the original transaction, even though
    // the caller allocated a new ID. Never replay a timed-out write.
    const bool repeated = awaiting_reply && args && method == last_method && *args == last_args;
    if (awaiting_reply && !repeated) {
        if (receive(response, busy_timeout_ms) < 0) return fail_request(method, false);
        awaiting_reply = false;
        if (last_method == "get" && !last_args.empty()) keep_late_value(last_args.front().second, response);
    }

    if (!repeated) {
        if (!send(packed_data)) return fail_request(method, false);
        pending_tid = tid;
        last_method = args ? method : "";
        if (args) last_args = *args;
        else last_args.clear();
    }

    // Receive response
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
    do {
        auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now()).count();
        if (receive(response, (remaining > 0) ? static_cast<int>(remaining) : 0) < 0) {
            awaiting_reply = !connection_lost;
            return fail_request(method, true);
        }
        awaiting_reply = false;

        #if !defined(NEROSHOP_USE_PROTOBUF)
        reply = std::move(response);
        return RequestFailure::None;
        #else
        // Parse the response
        neroshop::DhtMessage resp_msg;
        if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size())) ||
            (!resp_msg.has_response() && !resp_msg.has_error())) return fail_request(method, true);
        // The daemon echoes the tid in responses. Errors carry none, but with one request in flight
        // at a time, an error read here can only be the answer to this request
        if (resp_msg.has_response() && !resp_msg.response().tid().empty() && resp_msg.response().tid() != pending_tid) continue;
        reply = response;
        if (resp_msg.has_error()) {
            const auto& detail = resp_msg.error().data();
            if (detail == "sqlite:full") db::WriteStatus::failed(SQLITE_FULL);
            if (detail == "sqlite:write") db::WriteStatus::failed(SQLITE_ERROR);
        }
        return RequestFailure::None;
        #endif
    } while (std::chrono::steady_clock::now() < deadline);
    awaiting_reply = !connection_lost;
    return fail_request(method, true);
}

//-----------------------------------------------------------------------------

// The daemon does not keep what it gets from other nodes, so a value that took longer than the timeout
// would never arrive, no matter how often it is asked for
void Client::keep_late_value(const std::string& key, const std::vector<uint8_t>& response) {
    #if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::DhtMessage message;
    if (response.size() > 1000000 || !message.ParseFromArray(response.data(), static_cast<int>(response.size())) || message.has_error()) return;
    const auto& data = message.response().response().data();
    const auto it = data.find("value");
    if (it == data.end()) return;
    if (late_values.size() >= 100) late_values.clear();
    late_values[key] = it->second;
    #endif
}

//-----------------------------------------------------------------------------

std::string Client::take_late_value(const std::string& key) {
    std::lock_guard<std::mutex> lock(mutex);
    const auto it = late_values.find(key);
    if (it == late_values.end()) return "";
    const std::string value = std::move(it->second);
    late_values.erase(it);
    return value;
}

//-----------------------------------------------------------------------------

void Client::put(const std::string& key, const std::string& value, std::vector<uint8_t>& reply) {
    request("put", {{"key", key}, {"value", value}}, reply, 60000);
}

//-----------------------------------------------------------------------------

void Client::put(const std::string& key, const std::string& value, std::vector<uint8_t>& reply, int timeout_ms) {
    request("put", {{"key", key}, {"value", value}}, reply, timeout_ms, timeout_ms);
}

//-----------------------------------------------------------------------------

void Client::get(const std::string& key, std::vector<uint8_t>& reply) {
    request("get", {{"key", key}}, reply, 5000);
}

//-----------------------------------------------------------------------------

void Client::get_local(const std::string& key, std::vector<uint8_t>& reply) {
    request("get", {{"key", key}, {"local", "1"}}, reply, 5000);
}

//-----------------------------------------------------------------------------

void Client::get(const std::string& key, std::vector<uint8_t>& reply, int timeout_ms) {
    request("get", {{"key", key}}, reply, timeout_ms, timeout_ms);
}

//-----------------------------------------------------------------------------

void Client::set(const std::string& key, const std::string& value, std::vector<uint8_t>& reply) {
    request("set", {{"key", key}, {"value", value}}, reply, 60000);
}

//-----------------------------------------------------------------------------

void Client::remove(const std::string& key, std::vector<uint8_t>& reply) {
    request("remove", {{"key", key}}, reply, 60000);
}

//-----------------------------------------------------------------------------

void Client::clear(std::vector<uint8_t>& reply) {
    request("clear", {}, reply, 60000);
}

//-----------------------------------------------------------------------------

//-----------------------------------------------------------------------------

bool Client::ping() {
#if defined(NEROSHOP_USE_PROTOBUF)
    std::vector<uint8_t> reply;
    request("ping", {}, reply, 500, 500);
    DhtMessage message;
    if (reply.empty() || !message.ParseFromArray(reply.data(), static_cast<int>(reply.size())) ||
        !message.has_response()) return false;
    const auto& response = message.response();
    const auto& data = response.response().data();
    const auto id = data.find("id");
    return response.version() == NEROSHOP_DHT_VERSION && response.tid() == std::to_string(last_tid.load())
        && id != data.end() && !id->second.empty();
#else
    return false;
#endif
}

void Client::close_locked() {
    std::lock_guard<std::mutex> guard(descriptor_mutex);
    connection_lost = true;
    ++generation;
    if (sockfd >= 0) sockets::close(std::exchange(sockfd, -1));
    inbox.clear();
    last_method.clear();
    last_args.clear();
    late_values.clear();
    pending_tid.clear();
    awaiting_reply = false;
}

void Client::close() {
    std::lock_guard<std::mutex> lock(mutex);
    close_locked();
}

void Client::shutdown() {
    std::lock_guard<std::mutex> guard(descriptor_mutex);
    connection_lost = true;
    if (sockfd >= 0) ::shutdown(sockfd, SHUT_RDWR);
}

void Client::disconnect() {
    shutdown();
    close();
}

bool Client::reconnect(uint16_t port, std::string address) {
    return connect(port, std::move(address));
}

//-----------------------------------------------------------------------------

neroshop::Client * Client::get_main_client() {
    static neroshop::Client client_obj {};
    return &client_obj;
}

//-----------------------------------------------------------------------------

sockets::Handle Client::get_socket() const {
    std::lock_guard<std::mutex> guard(descriptor_mutex);
    return sockfd;
}

//-----------------------------------------------------------------------------

int Client::get_max_buffer_recv_size() const {
    std::lock_guard<std::mutex> guard(descriptor_mutex);
    int max_buffer_size;
    socklen_t bufferSizeLen = sizeof(max_buffer_size);
    if (sockets::getsockopt(sockfd, SOL_SOCKET, SO_RCVBUF, &max_buffer_size, &bufferSizeLen) == 0) {
        // `max_buffer_size` contains the maximum receive buffer size
        std::cout << "Maximum receive buffer size: " << max_buffer_size << " bytes" << std::endl;
    } else {
        perror("getsockopt"); // Failed to retrieve the maximum receive buffer size
        return -1; // Return an error value indicating failure
    }
    return max_buffer_size;
}

//-----------------------------------------------------------------------------
//-----------------------------------------------------------------------------

bool Client::is_connected() const {
    return !connection_lost;
}

//-----------------------------------------------------------------------------

}
