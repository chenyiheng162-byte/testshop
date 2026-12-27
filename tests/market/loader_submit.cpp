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

    // Five catalog reads and two writes all wait for shutdown.
    // None should have to finish before a local login can start.
    fake::stopped.clear();
    std::promise<void> writing[2], login;
    std::atomic<int> finished{0};
    {
        ValueLoader loader({}, 12345);
        for (int i = 0; i < 5; ++i) loader.load(std::to_string(i));
        {
            std::unique_lock<std::mutex> lock(fake::mutex);
            assert(fake::changed.wait_for(lock, 5s, [] { return fake::networkReads == 5; }));
        }
        for (int i = 0; i < 2; ++i) {
            loader.submit([&, i](Client* client) {
                assert(client && std::this_thread::get_id() != caller);
                writing[i].set_value();
                fake::waitForShutdown(client);
                ++finished;
            });
        }
        for (auto& write : writing) {
            assert(write.get_future().wait_for(2s) == std::future_status::ready);
        }
        loader.submit([&](Client*) { login.set_value(); }, false);
        assert(login.get_future().wait_for(2s) == std::future_status::ready);
    }
    assert(finished == 2 && fake::live == 0);

    // Pending stock reads share the network limit. Shutdown cancels both
    // the blocked requests and the ones that haven't started.
    fake::stopped.clear();
    fake::networkReads = 0;
    {
        ValueLoader loader({}, 12345);
        for (int i = 0; i < 10; ++i)
            loader.loadFresh(std::to_string(i), [](const auto&...) { assert(false); });
        std::unique_lock<std::mutex> lock(fake::mutex);
        assert(fake::changed.wait_for(lock, 5s, [] { return fake::networkReads == 5; }));
    }
    assert(fake::networkReads == 5 && fake::live == 0);
}
