#pragma once

// Link these Client methods in place of client.cpp. No socket or daemon needed.
#include "core/protocol/transport/client.hpp"
#include <atomic>
#include <cassert>
#include <condition_variable>

namespace fake {
inline std::atomic<bool> online{true};
inline std::atomic<int> connections{0};
inline std::atomic<int> live{0};
inline std::mutex mutex;
inline std::condition_variable changed;
inline std::atomic<neroshop::Client*> stopped{nullptr};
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
    fake::stopped = this;
    fake::changed.notify_all();
}

void Client::get_local(const std::string&, std::vector<uint8_t>&) {}
void Client::get(const std::string&, std::vector<uint8_t>&, int) {}
}
