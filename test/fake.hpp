#pragma once
#include "scenario.hpp"
#include "src/core/protocol/transport/client.hpp"
#include "src/core/protocol/rpc/protobuf.hpp"
#include "src/gui/value_loader.hpp"
#include "src/neroshop_config.hpp"
#include <arpa/inet.h>
#include <atomic>
#include <poll.h>
#include <csignal>
using namespace neroshop; using namespace std::chrono_literals; using R = ValueLoader::Result;
static int failures = 0;
#include <execinfo.h>
#include <unistd.h>
static bool crash_handler = [] { for (int s : {SIGTRAP, SIGSEGV, SIGABRT, SIGILL}) std::signal(s, [](int s) { void* b[40]; int n = backtrace(b, 40); backtrace_symbols_fd(b, n, 1); _exit(100 + s); }); return true; }();
#define CHECK(name, c) do { bool passed_ = (c); std::printf("%s %s\n", passed_ ? "PASS" : "FAIL", name); std::fflush(stdout); failures += !passed_; } while (0)
struct Got { std::mutex m; std::condition_variable cv; std::vector<std::pair<std::string, R>> l; std::map<std::string, std::string> v; std::vector<double> at; Clock::time_point t = Clock::now();
    void add(const std::string& k, const std::string& x, R r) { std::scoped_lock g(m); l.push_back({k, r}); v[k] = x; at.push_back(since(t)); cv.notify_all(); }
    bool wait(size_t n, int ms) { std::unique_lock g(m); return cv.wait_for(g, std::chrono::milliseconds(ms), [&] { return l.size() >= n; }); } R result(const std::string& k) { std::scoped_lock g(m); for (auto& p : l) if (p.first == k) return p.second; return R::NoReply; } };
// key names say what the daemon does: "L.." has it locally, "E.." error, "S.." no reply, "W<ms>.." waits, "D.." drops the connection
struct Fake { int fd; uint16_t port; std::atomic<bool> stop{false}; std::vector<std::thread> t; std::atomic<int> conns{0}, busy{0}, most{0}; std::mutex m; std::vector<std::string> gets, removes; std::vector<int> fds; std::map<std::string, std::string> values; std::atomic<bool> use_values{false}; void put(const std::string& k, const std::string& v) { std::scoped_lock g(m); values[k] = v; use_values = true; }
    Fake(uint16_t p = 0) { fd = ::socket(AF_INET, SOCK_STREAM, 0); int one = 1; setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one); sockaddr_in a{}; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); a.sin_port = htons(p); socklen_t n = sizeof a; if (::bind(fd, (sockaddr*) &a, n)) abort(); getsockname(fd, (sockaddr*) &a, &n); port = ntohs(a.sin_port); ::listen(fd, 20);
        t.emplace_back([this] { while (!stop) { pollfd p{fd, POLLIN, 0}; if (::poll(&p, 1, 50) <= 0) continue; int c = ::accept(fd, 0, 0); conns++; std::scoped_lock g(m); fds.push_back(c); t.emplace_back([this, c] { serve(c); }); } }); }
    bool has(const std::string& k) { std::scoped_lock g(m); return values.count(k); } std::string value(const std::string& k) { std::scoped_lock g(m); return values[k]; }
    void serve(int c) { std::vector<uint8_t> in; uint8_t b[4096]; while (!stop) { pollfd p{c, POLLIN, 0}; if (::poll(&p, 1, 50) <= 0) continue; ssize_t n = ::recv(c, b, sizeof b, 0); if (n <= 0) break; in.insert(in.end(), b, b + n); size_t s = get_message_size(in); if (!s || in.size() < s) continue;
            DhtMessage q; q.ParseFromArray(in.data(), s); in.erase(in.begin(), in.begin() + s); std::string k = q.query().args().at("key"); bool local = q.query().args().count("local"); DhtMessage r; const std::string tid = q.query().tid();
            if (q.query().query() == "remove") { std::scoped_lock g(m); removes.push_back(k); r.mutable_response()->set_tid(tid); }
            else if (local && (k[0] != 'L' || (use_values && !has(k)))) { r.mutable_error()->set_message("Key not found"); r.mutable_error()->set_tid(tid); }
            else { if (!local) { { std::scoped_lock g(m); gets.push_back(k); } int x = ++busy; for (int y = most; x > y && !most.compare_exchange_weak(y, x);) {} if (k[0] == 'W') for (auto end = Clock::now() + std::chrono::milliseconds(atoi(k.c_str() + 1)); Clock::now() < end && !stop;) std::this_thread::sleep_for(5ms); --busy; }
                if (k[0] == 'S') continue; if (k[0] == 'D') break;
                if (k[0] == 'E' || (use_values && !has(k))) { r.mutable_error()->set_message("Key not found"); r.mutable_error()->set_tid(tid); } else { r.mutable_response()->set_tid(tid); (*r.mutable_response()->mutable_response()->mutable_data())["value"] = use_values ? value(k) : "value of " + k + std::string(k[0] == 'L' ? 20000 : 0, 'x'); } }
            std::vector<uint8_t> o(r.ByteSizeLong()); r.SerializeToArray(o.data(), o.size()); if (::send(c, o.data(), o.size(), MSG_NOSIGNAL) < 0) break; } ::shutdown(c, SHUT_RDWR); }
    ~Fake() { stop = true; t[0].join(); for (size_t i = 1; i < t.size(); i++) t[i].join(); for (int f : fds) ::close(f); ::close(fd); } };
