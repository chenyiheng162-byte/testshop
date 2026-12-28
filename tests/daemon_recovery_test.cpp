// From the repository root, with no Qt or generated protobuf files:
// c++ -std=c++17 -pthread -DNEROSHOP_USE_SYSTEM_SOCKETS -DFMT_HEADER_ONLY -Iexternal/fmt/include tests/daemon_recovery_test.cpp src/core/protocol/transport/{client,server}.cpp -o daemon_recovery_test
// Add -DTEST_QT_TIMER -fPIC and the Qt5Core flags to time the Qt event loop.
#include "../src/core/protocol/transport/server.hpp"
#include "../src/core/tools/logger.hpp"
#ifdef TEST_QT_TIMER
#include <QCoreApplication>
#include <QTimer>
#endif

#include "../src/gui/daemon_recovery.hpp"

#include <algorithm>
#include <csignal>
#include <sys/wait.h>
#include <thread>

using namespace neroshop;
using namespace std::chrono_literals;

static int failures = 0;
static void check(bool passed, const char *what) {
    std::cout << (passed ? "ok    " : "FAIL  ") << what << std::endl;
    if (!passed) ++failures;
}

static void require(bool ok) {
    if (!ok) {
        perror("test setup");
        std::exit(2);
    }
}

static void lost_reply() {
    int pair[2];
    require(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
    const auto child = fork();
    require(child >= 0);
    if (child == 0) {
        ::close(pair[0]);
        char request[2];
        if (::recv(pair[1], request, 2, MSG_WAITALL) != 2) _exit(1);
        if (::write(pair[1], "\x12\x05", 2) != 2) _exit(1);
        pause();
        _exit(1);
    }
    ::close(pair[1]);
    Client client(pair[0], {});
    client.send({0x0a, 0});
    std::vector<uint8_t> reply;
    check(client.receive(reply, 100) < 0 && client.is_connected(), "partial reply is not EOF");
    require(kill(child, SIGKILL) == 0);
    int status;
    require(waitpid(child, &status, 0) == child && WIFSIGNALED(status));
    check(client.receive(reply) < 0 && reply.empty() && !client.is_connected(), "SIGKILL wakes the pending request");
    client.disconnect();
    check(client.get_socket() == -1, "disconnect releases the descriptor");
    int next[2];
    require(socketpair(AF_UNIX, SOCK_STREAM, 0, next) == 0);
    require(next[0] == pair[0]);
    client.disconnect();
    check(fcntl(next[0], F_GETFD) >= 0, "a second disconnect leaves a reused descriptor alone");
    ::close(next[0]);
    ::close(next[1]);
}

static void tcp() {
    const char *host = "127.0.0.1";
    int fd = ::socket(AF_INET, SOCK_STREAM, 0);
    require(fd >= 0);
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t size = sizeof(addr);
    if (::bind(fd, reinterpret_cast<sockaddr*>(&addr), size) < 0) {
        require(errno == EPERM || errno == EACCES);
        check(!ipcPortAvailable(0), "bind denied does not authorize a launch");
        std::cout << "SKIP  TCP bind denied by sandbox\n";
        ::close(fd);
        return;
    }
    require(getsockname(fd, reinterpret_cast<sockaddr*>(&addr), &size) == 0);
    const auto port = ntohs(addr.sin_port);
    check(!ipcPortAvailable(port), "bound port without a listener is occupied");
    require(::listen(fd, 1) == 0);
    check(!ipcPortAvailable(port), "foreign listener blocks launch");
    ::close(fd);
    Client client;
    check(!client.connect(port, host) && !client.is_connected() && client.get_socket() < 0,
          "refusal leaves no stale socket");
    for (int i = 0; i < 10; ++i) {
        Server server(host, port);
        require(server.listen());
        check(!ipcPortAvailable(port), "cannot share a live TCP listener");
        if (!client.reconnect(port, host)) {
            check(false, "reconnect opens a fresh socket");
            return;
        }
        require(server.accept());
        auto peer = server.take_client();
        peer->send({0x12, 0});
        std::vector<uint8_t> reply;
        check(client.receive(reply) == 2, "reply on a fresh TCP connection");
        peer.reset();
        require(client.receive(reply) < 0);
        client.disconnect();
    }
}

// A serialized DhtMessage carrying a "put" query with a key and a value.
static const uint8_t writeQuery[] = {
    0x0a, 32, 0x0a, 3, '1', '.', '0', 0x12, 3, 'p', 'u', 't',
    0x1a, 8, 0x0a, 3, 'k', 'e', 'y', 0x12, 1, 'k',
    0x1a, 10, 0x0a, 5, 'v', 'a', 'l', 'u', 'e', 0x12, 1, 'v'
};

static void request_failures() {
    int pair[2];
    require(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
    Client client(pair[0], {});
    Client peer(pair[1], {});
    // The same key as writeQuery, without the value.
    const std::vector<uint8_t> get{
        0x0a, 20, 0x0a, 3, '1', '.', '0', 0x12, 3, 'g', 'e', 't',
        0x1a, 8, 0x0a, 3, 'k', 'e', 'y', 0x12, 1, 'k'
    };
    const std::vector<uint8_t> put(std::begin(writeQuery), std::end(writeQuery));
    std::vector<uint8_t> reply, received;
    const auto none = RequestFailure::None;

    // Checkout first reads a listing. A timeout must reach the GUI even if no put follows.
    client.exchange("get", get, "", reply, 20, 20);
    const auto read = client.take_request_failure();
    check(read == RequestFailure::ReadFailed && reply.empty() && peer.receive(received, 100) > 0 && received == get,
          "a timed out listing read is reported");
    client.exchange("put", put, "", reply, 20, 20);
    const auto blocked = client.take_request_failure();
    check(blocked == RequestFailure::WriteNotSent && peer.receive(received, 10) < 0,
          "waiting for a late answer prevents sending a new write");

    peer.send({0x12, 0});
    client.exchange("put", put, "", reply, 100, 20);
    const auto sent = client.take_request_failure();
    check(sent == RequestFailure::WriteUnconfirmed && reply.empty() &&
          peer.receive(received, 100) > 0 && received == put,
          "only a sent write with a lost reply needs verification");
    peer.send({0x1a, 0}); // Late error reply to the put.
    peer.send({0x12, 0}); // Reply to the next request.
    check(client.exchange("get", get, "", reply, 100, 100) == none &&
          reply == std::vector<uint8_t>{0x12, 0} && client.take_request_failure() == none &&
          peer.receive(received, 100) > 0 && received == get,
          "a late reply is drained without replaying the write or repeating its warning");
    client.disconnect();
    client.get("listing", reply);
    check(reply.empty() && client.take_request_failure() == RequestFailure::ReadFailed &&
          client.take_request_failure() == none, "offline checkout read is reported once");
    client.get_local("listing", reply);
    check(client.take_request_failure() == RequestFailure::ReadFailed, "local lookup is a read");
    client.put("key", "value", reply);
    check(client.take_request_failure() == RequestFailure::WriteNotSent, "offline put was not sent");
    client.set("key", "value", reply);
    check(client.take_request_failure() == RequestFailure::WriteNotSent, "offline set was not sent");
    client.remove("key", reply);
    check(client.take_request_failure() == RequestFailure::WriteNotSent, "offline remove was not sent");
    client.clear(reply);
    check(client.take_request_failure() == RequestFailure::WriteNotSent, "offline clear was not sent");

    require(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0);
    Client broken(pair[0], {});
    ::close(pair[1]);
    check(broken.exchange("put", put, "", reply, 20, 20) == RequestFailure::WriteNotSent &&
          broken.take_request_failure() == RequestFailure::WriteNotSent,
          "failed send is not a lost reply");
}

// The child accepts a ping and then waits for one request. A partial response
// lets the parent kill it (or stop the worker) at a known point in the write.
struct Daemon {
    pid_t pid;
    int fd;
    int notice;

    explicit Daemon(bool valid = true) {
        int pair[2], ready[2];
        require(socketpair(AF_UNIX, SOCK_STREAM, 0, pair) == 0 && pipe(ready) == 0);
        pid = fork();
        require(pid >= 0);
        if (!pid) {
            ::close(pair[0]);
            ::close(ready[0]);
            alarm(10);
            const int peer = pair[1];
            char bytes[2];
            if (::recv(peer, bytes, 2, MSG_WAITALL) != 2) _exit(2);
            if (::write(peer, valid ? "\x12\x00" : "??", 2) != 2) _exit(3);
            uint8_t query[sizeof(writeQuery)];
            if (::recv(peer, query, sizeof(query), MSG_WAITALL) != sizeof(query)) _exit(0);
            if (std::memcmp(query, writeQuery, sizeof(query))) _exit(5);
            if (::write(peer, "\x12\x05", 2) != 2 || ::write(ready[1], "!", 1) != 1) _exit(4);
            while (::read(peer, bytes, 2) > 0) {}
            _exit(0);
        }
        ::close(pair[1]);
        ::close(ready[1]);
        fd = pair[0];
        notice = ready[0];
    }

    std::unique_ptr<Client> connect() {
        if (fd < 0) return {};
        return std::make_unique<Client>(std::exchange(fd, -1), sockaddr_in{});
    }

    bool got_request(int ms) const {
        pollfd pfd{notice, POLLIN, 0};
        char byte;
        return ::poll(&pfd, 1, ms) > 0 && ::read(notice, &byte, 1) == 1;
    }

    void crash() {
        require(pid > 0 && kill(pid, SIGKILL) == 0);
        int status;
        require(waitpid(pid, &status, 0) == pid && WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL);
        pid = -1;
    }

    ~Daemon() {
        if (fd >= 0) ::close(fd);
        ::close(notice);
        if (pid > 0) require(waitpid(pid, nullptr, 0) == pid);
    }
};

using Clock = std::chrono::steady_clock;
static bool probe(Client& client) {
    std::vector<uint8_t> reply;
    client.exchange("ping", {0x0a, 0}, "", reply, 200, 200);
    return reply == std::vector<uint8_t>{0x12, 0};
}

template<class Predicate>
static bool until(Predicate done) {
    auto end = Clock::now() + 2s;
    while (!done() && Clock::now() < end) std::this_thread::sleep_for(2ms);
    return done();
}

static void recover(bool idle) {
    Daemon first;
    std::unique_ptr<Daemon> replacement;
    const std::vector<uint8_t> put(std::begin(writeQuery), std::end(writeQuery));
    Client main;
    std::atomic<int> starts{0};
    std::atomic<bool> ready{false};
    DaemonRecovery recovery(main, [&] {
        return ready ? replacement->connect() : first.connect();
    }, probe, [&](const auto&) {
        if (replacement) return false; // Already starting, but not ready to accept.
        replacement = std::make_unique<Daemon>();
        ++starts;
        return true;
    }, 30ms, 200ms);
    require(until([&] { return main.is_connected(); }));
    std::vector<uint8_t> reply;
    std::thread request;
    if (!idle) {
        request = std::thread([&] { main.exchange("put", put, "", reply, 5000, 5000); });
        require(first.got_request(1000));
    }
    auto start = Clock::now();
    first.crash();
    if (request.joinable()) request.join();
    check(until([&] { return !main.is_connected(); }), "loss reported before recovery");
    std::cout << "loss in " << std::chrono::duration<double, std::milli>(Clock::now() - start).count() << " ms\n";
    check(main.take_request_failure() == (idle ? RequestFailure::None : RequestFailure::WriteUnconfirmed)
          && reply.empty(), "only an interrupted write needs verification");
    require(until([&] { return starts.load() > 0; }));
    std::this_thread::sleep_for(250ms); // Still starting after the cooldown.
    ready = true;
    check(until([&] { return main.is_connected(); }) && starts == 1, "delayed replacement, one launch");
    check(!replacement->got_request(60), "no replay on the new socket");
    std::thread next([&] { main.exchange("put", put, "", reply, 5000, 5000); });
    require(replacement->got_request(1000));
    std::atomic<bool> waiting{false};
    std::vector<uint8_t> queuedReply;
    std::thread queued([&] {
        waiting = true;
        main.exchange("put", put, "", queuedReply, 5000, 5000);
    });
    require(until([&] { return waiting.load(); }));
    start = Clock::now();
    recovery.stop();
    next.join();
    queued.join();
    const auto elapsed = Clock::now() - start;
    std::vector<uint8_t> readReply;
    main.get("listing", readReply);
    check(main.take_request_failure() == RequestFailure::WriteUnconfirmed &&
          main.take_request_failure() == RequestFailure::None,
          "a queued write and a read cannot hide an unconfirmed write");
    std::cout << "stop with pending request in " << std::chrono::duration<double, std::milli>(elapsed).count() << " ms\n";
    check(elapsed < 500ms && reply.empty() && queuedReply.empty() && !main.is_connected(), "worker shutdown interrupts the request and its waiter");
    std::this_thread::sleep_for(70ms);
    check(starts == 1, "closing does not start a daemon");
}

static void repeated_recovery() {
    Client main;
    std::unique_ptr<Daemon> daemons[6];
    std::atomic<int> starts{0};
    DaemonRecovery recovery(main, [&] {
        const int n = starts;
        return n && n <= 6 ? daemons[n - 1]->connect() : std::unique_ptr<Client>{};
    }, probe, [&](const auto&) {
        if (starts < 6) daemons[starts] = std::make_unique<Daemon>();
        ++starts;
        return true;
    }, 10ms, 200ms);
    for (int i = 0; i < 6; ++i) {
        if (!until([&] { return starts == i + 1 && main.is_connected(); })) {
            check(false, "stable connections restore the launch budget");
            return;
        }
        if (i < 3) std::this_thread::sleep_for(350ms);
        daemons[i]->crash();
    }
    std::this_thread::sleep_for(400ms);
    check(starts == 6 && !main.is_connected(), "three short-lived verified connections exhaust the new budget");
}

static void unavailable(int argc, char **argv) {
    Daemon external;
    Client main;
    std::atomic<bool> ready{false};
    std::vector<Clock::time_point> launches;
    std::atomic<int> calls{0};
    DaemonRecovery recovery(main, [&] {
        ++calls;
        std::this_thread::sleep_for(50ms);
        return ready ? external.connect() : std::unique_ptr<Client>{};
    }, probe, [&](const auto&) {
        launches.push_back(Clock::now());
        const auto pid = fork();
        if (!pid) _exit(1); // The daemon exits before binding a port.
        require(pid > 0 && waitpid(pid, nullptr, 0) == pid);
        return true;
    }, 10ms, 100ms);
    // Measure dialing alone. Forking under a sanitizer can pause every thread.
    require(until([&] { return calls >= 7; }));
#ifdef TEST_QT_TIMER
    QCoreApplication app(argc, argv);
#endif
    const int end = calls + 10;
    double longest = 0;
    int ticks = 0;
    auto last = Clock::now();
    auto tick = [&] {
        require(!main.is_connected());
        auto now = Clock::now();
        longest = std::max(longest, std::chrono::duration<double, std::milli>(now - last).count());
        ++ticks;
        last = now;
    };
#ifdef TEST_QT_TIMER
    QTimer timer;
    QObject::connect(&timer, &QTimer::timeout, [&] {
        tick();
        if (calls >= end) app.quit();
    });
    timer.start(5);
    app.exec();
#else
    while (calls < end) {
        std::this_thread::sleep_for(5ms);
        tick();
    }
#endif
    ready = true;
    check(until([&] { return main.is_connected(); }), "external start still works after the launch limit");
    recovery.stop();
    std::cout << ticks << " foreground ticks, max gap " << longest << " ms during slow connection attempts\n";
    check(longest < 50 && ticks > 50, "foreground keeps running");
    check(launches.size() == 3 && launches[1] - launches[0] >= 100ms &&
          launches[2] - launches[1] >= 100ms, "launches are spaced and capped even when the daemon never returns");
}

static void occupied() {
    Daemon stranger(false), external;
    Client main;
    std::atomic<bool> ready{false};
    std::atomic<int> checks{0};
    int calls = 0;
    bool triedWhileOccupied = false;
    DaemonRecovery recovery(main, [&] {
        ++calls;
        return ready ? external.connect() : stranger.connect();
    }, probe, [&](const auto&) {
        if (calls == 1) triedWhileOccupied = true;
        ++checks;
        return false; // A slow external process is still present.
    }, 20ms, 100ms);
    require(until([&] { return checks >= 2; }));
    check(!main.is_connected() && !triedWhileOccupied, "foreign reply neither connects nor triggers launch");
    ready = true;
    check(until([&] { return main.is_connected(); }), "attach when an external daemon becomes ready");
    recovery.stop();
}

static void quit_during_connect() {
    Client main;
    std::atomic<int> starts{0};
    std::atomic<bool> dialing{false};
    DaemonRecovery recovery(main, [&] {
        dialing = true;
        std::this_thread::sleep_for(80ms);
        return std::unique_ptr<Client>{};
    }, probe, [&](const auto&) { ++starts; return true; });
    require(until([&] { return dialing.load(); }));
    auto start = Clock::now();
    recovery.requestStop();
    const auto elapsed = Clock::now() - start;
    std::cout << "close while dialing in " << std::chrono::duration<double, std::milli>(elapsed).count() << " ms\n";
    recovery.stop();
    check(elapsed < 50ms && !starts, "quit while dialing cancels a pending launch");
}

int main(int argc, char **argv) {
    Logger::instance().set_log_to_file(false);
    alarm(20);
    lost_reply();
    request_failures();
    tcp();
    recover(false);
    recover(true);
    repeated_recovery();
    occupied();
    unavailable(argc, argv);
    quit_during_connect();
    return failures ? 1 : 0;
}
