// Link with value_loader.cpp without protobuf. The test client simulates
// a local miss followed by a slow network request, without opening sockets.
#include "../src/gui/value_loader.hpp"
#include "../src/core/protocol/transport/client.hpp"

#include <iostream>

using namespace std::chrono_literals;
namespace {
std::mutex gate;
std::condition_variable changed;
std::set<std::string> started, finished, delivered;
bool release = false;
int homeRequests = 0;
}

namespace neroshop {
Client::Client() = default;
Client::~Client() = default;
bool Client::connect(uint16_t, std::string) { return true; }
void Client::shutdown() {}
void Client::get_local(const std::string&, std::vector<uint8_t>&) {}
void Client::get(const std::string& key, std::vector<uint8_t>&, int) {
    std::unique_lock lock(gate);
    if (key == "home") ++homeRequests;
    started.insert(key);
    changed.notify_all();
    changed.wait(lock, [] { return release; });
    finished.insert(key);
    changed.notify_all();
}
}

int main() {
    {
        neroshop::ValueLoader loader([](const auto& key, const auto&, auto) {
            std::lock_guard lock(gate);
            delivered.insert(key);
            changed.notify_all();
        }, 0);
        loader.load("home", true);
        loader.load("shared", true);
        loader.load("shared");
        std::unique_lock lock(gate);
        const bool ready = changed.wait_for(lock, 5s, [] { return started.size() == 2; });
        loader.cancel("home", true);
        loader.cancel("shared", true);
        release = true;
        changed.notify_all();
        if (!ready || !changed.wait_for(lock, 5s, [] {
            return finished.size() == 2 && delivered.count("shared");
        })) {
            std::cerr << "Missing shared reply or stalled worker\n";
            return 1;
        }
        changed.wait_for(lock, 100ms, [] { return delivered.count("home"); });
        lock.unlock();
        loader.loadFresh("home", [](auto, const auto&, const auto&, auto) {
            std::lock_guard lock(gate);
            delivered.insert("reopened");
            changed.notify_all();
        });
        lock.lock();
        if (!changed.wait_for(lock, 5s, [] { return delivered.count("reopened"); }) || homeRequests != 2) {
            std::cerr << "Cancelled reply suppressed the next network read\n";
            return 1;
        }
    }
    if (delivered.count("home")) {
        std::cerr << "Delivered a reply after the last page unsubscribed\n";
        return 1;
    }
    std::cout << "Only the shared reply was delivered\n";
}
