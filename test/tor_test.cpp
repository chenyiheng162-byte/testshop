// The real Node::send_query() out of node.cpp, with a stand-in for the Tor connection
#include <arpa/inet.h>
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <memory>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
template <class... A> void log_info(A&&...) {} template <class... A> void log_warn(A&&...) {} template <class... A> void log_error(A&&...) {}
constexpr int SAM_DEFAULT_LOOKUP_TIMEOUT = 1;
namespace neroshop {
namespace string_tools { inline bool ends_with(const std::string& s, const std::string& e) { return s.size() >= e.size() && s.substr(s.size() - e.size()) == e; } }
enum class NetworkType { I2P, Tor };
struct TorManager { int get_socks_port() { return 1; } }; struct Sam { int get_socket() { return 1; } bool is_session_alive() { return true; } void datagram_send(std::string, std::vector<uint8_t>, std::chrono::milliseconds) {} };
static std::atomic<int> connects{0}, lost{0}, sent{0};
struct Socks5Client { int unanswered = 0; bool ok = false; Socks5Client(const char*, int) {} std::shared_ptr<TorManager> get_tor_manager() { return nullptr; }
    void connect(const char* d, int) { ++connects; std::this_thread::sleep_for(std::chrono::milliseconds(50)); if (d[0] == 'x') throw std::runtime_error("offline"); ok = true; }
    ssize_t send(const void*, size_t n, int) { ++sent; ++unanswered; return n; } ~Socks5Client() { lost += unanswered; } };
struct Node { std::unique_ptr<Sam> sam_client; std::unique_ptr<Socks5Client> socks5_client; std::unordered_map<std::string, std::unique_ptr<Socks5Client>> tor_peers; std::mutex tor_peers_mutex; std::condition_variable tor_peers_cv; std::set<std::string> tor_connecting;
    NetworkType get_network_type() { return NetworkType::Tor; } std::string get_address() { return std::string(56, 'a') + ".onion"; } uint16_t get_port() { return 1; }
    void send_query(const std::string&, uint16_t, const std::vector<uint8_t>&); };
#include "send_query.inc"
}
using namespace neroshop;
int main() { int bad = 0; auto check = [&](const char* n, bool ok) { std::printf("%s %s\n", ok ? "PASS" : "FAIL", n); bad += !ok; };
    { Node n; std::vector<std::thread> t; for (int i = 0; i < 8; i++) t.emplace_back([&] { n.send_query("peer", 1, {1, 2}); }); for (auto& x : t) x.join(); std::printf("8 queries to one peer: %d connections, %d sent, %d on a connection that was closed\n", connects.load(), sent.load(), lost.load()); check("one connection, no reply lost", connects == 1 && sent == 8 && lost == 0); }
    { connects = 0; Node n; auto s = std::chrono::steady_clock::now(); std::vector<std::thread> t; for (int i = 0; i < 8; i++) t.emplace_back([&, i] { n.send_query(i % 2 ? "x" : "p" + std::to_string(i), 1, {1}); }); for (auto& x : t) x.join(); double d = std::chrono::duration<double>(std::chrono::steady_clock::now() - s).count(); check("different peers at the same time; an offline one is tried once", connects == 5 && d < 0.15 && n.tor_connecting.empty() && n.tor_peers.size() == 4); }
    return bad; }
