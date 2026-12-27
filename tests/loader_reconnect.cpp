// Run with python3 tests/loader_reconnect.py
#include <atomic>
#include <future>
#include <iostream>
#include "value_loader.hpp"

namespace neroshop {
static std::atomic<int> connections, local, remote;
static bool fail;

class Client {
public:
    bool connect(uint16_t, const char*) {
        // Only the first worker can take the initial request. It keeps its
        // connection, so the second connect belongs to a network worker.
        return ++connections != 2 || !fail;
    }
    void get_local(const std::string&, std::vector<uint8_t>& reply) {
        ++local;
        reply.push_back(1); // No protobuf: a local miss with a live connection.
    }
    void get(const std::string&, std::vector<uint8_t>& reply, int) {
        ++remote;
        reply.push_back(1);
    }
    void shutdown() {}
};
}

#include "loader.inc"

int main() {
    using namespace neroshop;
    for (bool disconnect : {false, true}) {
        fail = disconnect;
        for (int i = 0; i < 50; ++i) {
            connections = local = remote = 0;
            std::promise<std::string> done;
            auto future = done.get_future();
            ValueLoader loader([&](auto key, auto, auto) { done.set_value(key); }, 0);
            loader.load("only-key");
            if (future.wait_for(std::chrono::seconds(3)) != std::future_status::ready ||
                future.get() != "only-key" || local != 1 + fail || remote != 1) {
                std::cerr << "connections=" << connections << " local=" << local
                          << " remote=" << remote << '\n';
                return 1;
            }
        }
        std::cout << "50 single-key handoffs passed, disconnect=" << fail << '\n';
    }
}
