#pragma once

// Link these Client methods in place of client.cpp. No socket or daemon needed.
#include "core/protocol/transport/client.hpp"
#include <atomic>
#include <cassert>
#include <condition_variable>
#include <set>

namespace fake {
inline std::atomic<bool> online{true};
inline std::atomic<int> connections{0};
inline std::atomic<int> live{0};
inline std::mutex mutex;
inline std::condition_variable changed;
inline std::set<neroshop::Client*> stopped;
inline int networkReads = 0;

inline void waitForShutdown(neroshop::Client* client) {
    std::unique_lock<std::mutex> lock(mutex);
    assert(changed.wait_for(lock, std::chrono::seconds(15), [&] { return stopped.count(client); }));
}
}

namespace neroshop {
Client::Client() { ++fake::live; }
Client::~Client() { --fake::live; }

bool Client::connect(uint16_t, std::string address) {
    assert(address == "127.0.0.1");
    ++fake::connections;
    return fake::online;
}

void Client::shutdown() {
    std::lock_guard<std::mutex> lock(fake::mutex);
    fake::stopped.insert(this);
    fake::changed.notify_all();
}

void Client::get_local(const std::string&, std::vector<uint8_t>&) {}
void Client::get(const std::string&, std::vector<uint8_t>&, int) {
    {
        std::lock_guard<std::mutex> lock(fake::mutex);
        ++fake::networkReads;
        fake::changed.notify_all();
    }
    fake::waitForShutdown(this);
}
}
