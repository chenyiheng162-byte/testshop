#include "core/protocol/p2p/node.hpp"
#include "core/market/image_transfer.hpp"
#include "core/version.hpp"
#include <cassert>

namespace neroshop {
// Only connect() fails. No socket, wallet or generated protobuf code needed.
int attempts = 0;
struct Socks5Client {
    Socks5Client(const char*, int) {}
    Socks5Client* get_tor_manager() { return nullptr; }
    int get_socks_port() { return 9050; }
    void connect(const char*, int) { ++attempts; throw std::runtime_error("refused"); }
    int send(const void*, size_t, int) { std::abort(); }
};
constexpr int SAM_DEFAULT_LOOKUP_TIMEOUT = 0;
struct SamClient {
    int get_socket() { return -1; }
    bool is_session_alive() { return false; }
    template<class... T> void datagram_send(const T&...) {}
};
struct DhtMessage {
    std::unordered_map<std::string, std::string> fields;
    DhtMessage* mutable_query() { return this; }
    auto* mutable_args() { return &fields; }
    void set_version(const char*) {}
    void set_query(const char*) {}
    void set_tid(const std::string&) {}
    size_t ByteSizeLong() { return 1; }
    bool SerializeToArray(void*, size_t) { return true; }
    bool ParseFromArray(const void*, size_t) { std::abort(); }
    bool has_response() { return false; }
    DhtMessage& response() { return *this; }
    const auto& data() { return fields; }
};
class RoutingTable {};
class KeyMapper {};
Node::Node(NetworkType, std::shared_ptr<TorManager>) {}
Node::~Node() { assert(pending_requests.empty()); }
NetworkType Node::get_network_type() { return NetworkType::Tor; }
std::string Node::get_id() const { return {}; }
std::vector<uint8_t> Node::frame_tor_message(const std::vector<uint8_t>& data) const { return data; }
std::string generate_transaction_id() { return "test"; }
#define log_info(...)
#define log_warn(...)
#define log_error(...)
#include "image_query.inc"
}

int main() {
    using namespace neroshop;
    Node node(NetworkType::Tor);
    Peer peer{std::string(56, 'a') + ".onion", 50881};
    node.send_query(peer.address, peer.port, {}); // Other callers still see no exception.
    bool polled = false;
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(20);
    auto reply = node.send_get_image(peer, "key", 0, deadline, [&] { return polled = true; });
    if (attempts != 2 || reply || polled) {
        std::cerr << "FAIL expected immediate failure without polling after connection refusal\n";
        return 1;
    }
}
