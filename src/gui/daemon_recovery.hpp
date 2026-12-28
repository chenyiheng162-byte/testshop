#pragma once

#include "../core/protocol/transport/client.hpp"

#include <condition_variable>
#include <functional>
#include <thread>

namespace neroshop {

// Use the listener's address and reuse policy. Any error means we cannot
// establish that the port is free, even if a connect failed.
inline bool ipcPortAvailable(uint16_t port) {
    const auto fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return false;
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons(port);
    int one = 1;
#ifdef _WIN32
    bool available = setsockopt(fd, SOL_SOCKET, SO_EXCLUSIVEADDRUSE,
                                reinterpret_cast<const char*>(&one), sizeof(one)) == 0;
#else
    bool available = setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one)) == 0;
#endif
    available = available && ::bind(fd, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0;
#ifdef _WIN32
    closesocket(fd);
#else
    ::close(fd);
#endif
    return available;
}

// Only the worker dials and verifies a candidate. The GUI reads the client's
// atomic state, so it never waits behind a connect, a ping or another request.
class DaemonRecovery {
public:
    using Dial = std::function<std::unique_ptr<Client>()>;
    using Verify = std::function<bool(Client&)>;
    // Return true for a launch attempt (even a failed exec), false if another
    // process owns the port or is still starting.
    using Launch = std::function<bool(const std::atomic<bool>&)>;
    using Delay = std::chrono::milliseconds;

    DaemonRecovery(Client& main, Dial dial, Verify verify, Launch launch,
                   Delay retry = Delay(1000), Delay cooldown = Delay(5000))
        : client(main), worker(&DaemonRecovery::run, this, std::move(dial),
                               std::move(verify), std::move(launch), retry, cooldown) {}

    ~DaemonRecovery() { stop(); }

    // Window close only signals cancellation. Destruction joins the worker.
    void requestStop() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            if (stopping.exchange(true)) return;
        }
        wake.notify_one();
        client.shutdown(); // Interrupt receive before waiting for the request lock.
    }

    void stop() {
        if (!worker.joinable()) return;
        requestStop();
        worker.join();
        client.disconnect();
    }

private:
    void run(Dial dial, Verify verify, Launch launch, Delay retry, Delay cooldown) {
        using Clock = std::chrono::steady_clock;
        auto nextLaunch = Clock::now();
        int attempts = 0;
        while (!stopping) {
            if (!client.is_connected()) {
                auto candidate = dial();
                if (stopping) break;
                if (candidate) {
                    // Even a wrong answer proves the port is occupied.
                    if (verify(*candidate)) {
                        std::lock_guard<std::mutex> lock(mutex);
                        if (stopping) break;
                        client.take_connection(*candidate);
                    }
                } else if (attempts < 3 && Clock::now() >= nextLaunch && launch(stopping)) {
                    ++attempts;
                    nextLaunch = Clock::now() + cooldown;
                }
            }
            if (client.is_connected()) {
                // A daemon that answers a ping and immediately exits still counts as a failure.
                const auto stable = Clock::now() + cooldown;
                while (!wait(Delay(100)) && client.check_connection()) {
                    if (Clock::now() >= stable) attempts = 0;
                }
                client.disconnect();
            }
            if (wait(retry)) break;
        }
    }

    bool wait(Delay delay) {
        std::unique_lock<std::mutex> lock(mutex);
        return wake.wait_for(lock, delay, [this] { return stopping.load(); });
    }

    Client& client;
    std::atomic<bool> stopping{false};
    std::mutex mutex;
    std::condition_variable wake;
    std::thread worker;
};

}
