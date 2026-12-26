// c++ -std=c++17 -pthread -include netinet/in.h -Isrc -DFMT_HEADER_ONLY -isystem external/fmt/include tests/market/loader_submit.cpp src/gui/value_loader.cpp -o loader_submit
#include "gui/value_loader.hpp"
#include "loader_client.hpp"
#include <future>

using namespace std::chrono_literals;
using neroshop::ValueLoader;
using neroshop::Client;

int main() {
    const auto caller = std::this_thread::get_id();
    // One call per job, even if the daemon is down. Local work shouldn't try IPC.
    for (bool online : {false, true}) {
        for (bool connect : {false, true}) {
            fake::online = online;
            fake::connections = 0;
            std::promise<void> done;
            std::atomic<int> calls{0};
            {
                ValueLoader loader({}, 12345);
                loader.submit([&](Client* client) {
                    assert(std::this_thread::get_id() != caller);
                    assert((client != nullptr) == (online && connect));
                    // the daemon can need more than the default 5 s to answer a write
                    assert(!client || client->write_timeout_ms() == 60000);
                    ++calls;
                    done.set_value();
                }, connect);
                assert(done.get_future().wait_for(5s) == std::future_status::ready);
            }
            assert(calls == 1 && fake::connections == (connect ? 1 : 0) && fake::live == 0);
        }
    }

    // A job may block waiting for a receipt. Destroying its loader should interrupt
    // that job's connection and join the worker, without relying on an IPC timeout.
    fake::stopped = nullptr;
    std::promise<void> started;
    bool finished = false;
    {
        ValueLoader loader({}, 12345);
        loader.submit([&](Client* client) {
            assert(client && std::this_thread::get_id() != caller);
            std::unique_lock<std::mutex> lock(fake::mutex);
            started.set_value();
            assert(fake::changed.wait_for(lock, 5s, [&] { return fake::stopped == client; }));
            finished = true;
        });
        assert(started.get_future().wait_for(5s) == std::future_status::ready);
    }
    assert(finished && fake::live == 0);
}
