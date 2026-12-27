#pragma once

// Force-included for Cart::load and registration tests. Stand in for transport and
// protobuf, and reject any fallback to the application's shared client.
#ifndef _WIN32
#include <netinet/in.h>
#endif
#include "core/protocol/transport/client.hpp"
#include <map>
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

struct DhtMessage {
    std::map<std::string, std::string> fields;
    bool ParseFromArray(const void* data, int size) {
        if (size) fields["value"] = std::string(static_cast<const char*>(data), size);
        return true;
    }
    bool has_error() const { return !fields.empty() && code() != 0; }
    int code() const {
        const auto& value = fields.at("value");
        return value == "partial" ? 9 : value == "self" ? 10 : value == "error" ? 8 : 0;
    }
    bool has_response() const { return !fields.empty() && !has_error(); }
    const DhtMessage& error() const { return *this; }
    const DhtMessage& response() const { return *this; }
    const auto& data() const { return fields; }
};
}
