#pragma once

// Force-include in the standalone market tests. Keep the real Client interface
// but supply deterministic replies without opening sockets or generating protobuf.
#ifndef _WIN32
#include <netinet/in.h>
#endif
#include "core/protocol/transport/client.hpp"
#include <map>

#define NEROSHOP_USE_PROTOBUF
#define PROTOBUF_HPP_NEROSHOP

namespace neroshop {
inline std::map<std::string, std::string> listings;
inline std::vector<std::string> removed;

inline Client::Client() = default;
inline Client::~Client() = default;
inline Client* Client::get_main_client() {
    static Client client;
    return &client;
}
inline void Client::get(const std::string& key, std::vector<uint8_t>& reply) {
    const auto& value = listings.at(key);
    reply.assign(value.begin(), value.end());
}
inline void Client::remove(const std::string& key, std::vector<uint8_t>&) {
    removed.push_back(key);
}

struct DhtMessage {
    std::map<std::string, std::string> fields;
    bool ParseFromArray(const void* bytes, int size) {
        if (size) fields["value"] = std::string(static_cast<const char*>(bytes), size);
        return true;
    }
    // "partial", "self" and "error" stand for the daemon's error replies
    bool has_error() const { return fields.count("value") && code() != 0; }
    int code() const {
        const auto& value = fields.at("value");
        return value == "partial" ? 9 : value == "self" ? 10 : value == "error" ? 8 : 0;
    }
    bool has_response() const { return !fields.empty() && !has_error(); }
    const DhtMessage& response() const { return *this; }
    const DhtMessage& error() const { return *this; }
    const auto& data() const { return fields; }
    std::string DebugString() const { return {}; }
};
} // namespace neroshop
