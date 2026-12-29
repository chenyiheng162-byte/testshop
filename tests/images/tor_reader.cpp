// Exercise run_tor's select/read loop without a listener, wallet or protobuf.
#include "core/protocol/p2p/node.hpp"
#include "core/tools/thread_pool.hpp"
#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cassert>
#include <cstring>
#include <csignal>
#include <thread>
using namespace std::chrono_literals;
namespace neroshop {
struct SamClient {};
struct KeyMapper {};
struct Socks5Client {
    int fd = -1;
    Socks5Client(const char*, int) {}
    ~Socks5Client() { if (fd >= 0) close(fd); }
    void adopt_socket(int socket) { fd = socket; }
    auto get_tor_manager() { return this; }
    int get_socks_port() { return 0; }
    int get_socket() { return fd; }
};
std::atomic<int> orders{0}, messages{0}, selects{0};
std::atomic<bool> hold{true}, largeStarted{false}, holdLarge{true};
int wake[2];
struct RoutingTable {
    static int add(Node& n, const std::string& key) {
        int fd[2];
        assert(socketpair(AF_UNIX, SOCK_STREAM, 0, fd) == 0);
        auto client = std::make_shared<Socks5Client>("", 0);
        client->adopt_socket(fd[0]);
        n.tor_peers[key] = client;
        return fd[1];
    }
    static void run(Node& n) { n.run_tor(); }
    static size_t charged(Node& n, const std::string& key) {
        std::scoped_lock lock(n.tor_peers_mutex);
        return n.tor_buffers.at(key).used->load();
    }
    static void stall(Node& n) {
        std::scoped_lock lock(n.tor_peers_mutex);
        auto& first = n.tor_buffers.at("0");
        assert(first.frame);
        first.last -= 31s;
    }
    static void stop(Node& n) { n.running = false; }
};
Node::Node(NetworkType, std::shared_ptr<TorManager>) : running(true) {}
Node::~Node() = default;
void Node::handle_tor_message(const std::shared_ptr<TorFrames::Frame>& frame, const std::string&, uint16_t,
                             const std::weak_ptr<Socks5Client>&, ThreadPool&) {
    const auto& data = frame->bytes;
    if (data.size() > 65536) {
        largeStarted = true;
        while (holdLarge) std::this_thread::sleep_for(1ms);
        return;
    }
    while (hold) std::this_thread::sleep_for(1ms);
    if (std::string(data.begin(), data.end()) == "order") ++orders;
    else ++messages;
}
#define log_warn(...)
#define log_error(...)
#define log_info(...)
#define select(...) (++selects, ::select(__VA_ARGS__))
#include "tor_reader.inc"
}
using namespace neroshop;
static void sendFrame(int fd, uint32_t length, std::string body) {
    uint32_t size = htonl(length);
    body = std::string(reinterpret_cast<char*>(&size), 4) + body;
    assert(send(fd, body.data(), body.size(), 0) == ssize_t(body.size()));
}
int main() {
    std::signal(SIGPIPE, SIG_IGN);
    Node n(NetworkType::Tor);
    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, wake) == 0);
    int burst = RoutingTable::add(n, "burst"), normal = RoutingTable::add(n, "normal");
    std::vector<int> slow;
    for (int i = 0; i < 6; ++i) slow.push_back(RoutingTable::add(n, std::to_string(i)));
    auto order = [&] { sendFrame(normal, 63, std::string(58, 'a') + "order"); };
    std::thread reader(RoutingTable::run, std::ref(n));
    sendFrame(slow[0], 4 << 20, "x");
    std::string batch;
    for (int i = 0; i < 600; ++i) batch += std::string("\0\0\0<", 4) + std::string(60, 'b');
    auto sender = std::async(std::launch::async, [&] { return send(burst, batch.data(), batch.size(), 0); });
    std::this_thread::sleep_for(200ms);
    auto before = selects.load();
    std::this_thread::sleep_for(200ms);
    assert(selects - before < 50); // A paused readable fd must be left out of select.
    assert(RoutingTable::charged(n, "burst") == 4 << 20);
    order();
    for (int i = 0; i < 100 && !RoutingTable::charged(n, "normal"); ++i) std::this_thread::sleep_for(10ms);
    assert(RoutingTable::charged(n, "normal")); // Admitted while the other connection is still paused.
    hold = false;
    for (int i = 0; i < 200 && (!orders || messages < 600); ++i) std::this_thread::sleep_for(10ms);
    std::cout << "burst delivered: " << messages << ", orders: " << orders << std::endl;
    assert(orders == 1 && messages == 600 && sender.get() == ssize_t(batch.size()));
    // Slow processing of a full image frame must leave a worker for orders.
    sendFrame(burst, 131200, std::string(131200, 'x'));
    for (int i = 0; i < 100 && !largeStarted; ++i) std::this_thread::sleep_for(10ms);
    assert(largeStarted);
    order();
    for (int i = 0; i < 100 && orders < 2; ++i) std::this_thread::sleep_for(10ms);
    assert(orders == 2);
    holdLarge = false;
    for (size_t i = 1; i < slow.size(); ++i) sendFrame(slow[i], 4 << 20, "x");
    std::this_thread::sleep_for(100ms);
    order();
    for (int i = 0; i < 100 && orders < 3; ++i) std::this_thread::sleep_for(10ms);
    assert(orders == 3);
    RoutingTable::stall(n);
    std::this_thread::sleep_for(250ms);
    order();
    for (int i = 0; i < 100 && orders < 4; ++i) std::this_thread::sleep_for(10ms);
    assert(orders == 4);
    RoutingTable::stop(n);
    reader.join();
    char byte;
    assert(recv(slow.front(), &byte, 1, MSG_DONTWAIT) == 0);
    for (size_t i = 1; i < slow.size(); ++i)
        assert(recv(slow[i], &byte, 1, MSG_DONTWAIT) < 0 && (errno == EAGAIN || errno == EWOULDBLOCK));
    for (int fd : slow) close(fd);
    close(normal);
    close(burst);
    close(wake[1]);
    std::cout << "Tor backpressure passed\n";
}
