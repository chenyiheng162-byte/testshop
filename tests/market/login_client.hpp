#pragma once

// Force-included only when testing Cart::load. Stand in for transport and
// protobuf, and reject any fallback to the application's shared client.
#ifndef _WIN32
#include <netinet/in.h>
#endif
#include "core/protocol/transport/client.hpp"
#include <map>
#include <cassert>
#include <stdexcept>

#define NEROSHOP_USE_PROTOBUF
#define PROTOBUF_HPP_NEROSHOP

namespace neroshop {
inline Client::Client() = default;
inline Client::~Client() = default;
inline Client* Client::get_main_client() { throw std::logic_error("unexpected shared client"); }

inline std::map<std::string, std::string> replies;
inline void Client::get(const std::string& key, std::vector<uint8_t>& reply) {
    const auto& value = replies.at(key);
    reply.assign(value.begin(), value.end());
}

inline void Client::remove(const std::string&, std::vector<uint8_t>&) { assert(false); }

struct DhtMessage {
    bool has_error() const { return false; }
    const DhtMessage& error() const { return *this; }
    std::string DebugString() const { return {}; }
    std::map<std::string, std::string> fields;
    bool ParseFromArray(const void* data, int size) {
        if (size) fields["value"] = std::string(static_cast<const char*>(data), size);
        return true;
    }
    bool has_response() const { return !fields.empty() && fields.at("value") != "error"; }
    const DhtMessage& response() const { return *this; }
    const auto& data() const { return fields; }
};
}
