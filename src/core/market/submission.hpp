#pragma once

#include "pending_write.hpp"
#include "../protocol/transport/client.hpp"

namespace neroshop {

inline bool readValue(Client& client, const std::string& key, std::string& value) {
    value.clear();
#ifdef NEROSHOP_USE_PROTOBUF
    std::vector<uint8_t> bytes;
    client.get(key, bytes);
    DhtMessage reply;
    if (bytes.empty() || !reply.ParseFromArray(bytes.data(), static_cast<int>(bytes.size()))
        || !reply.has_response()) return false;
    const auto& data = reply.response().response().data();
    auto it = data.find("value");
    if (it == data.end() || it->second.empty()) return false;
    value = it->second;
    return true;
#else
    return false;
#endif
}

inline bool updateValue(Client& client, const std::string& key, const std::string& value) {
    std::vector<uint8_t> bytes;
    client.set(key, value, bytes);
    return confirmedWrite(bytes);
}

inline bool putValue(Client& client, const std::string& key, const std::string& value,
                     PendingWrite *write = nullptr) {
    PendingWrite local;
    return (write ? *write : local).send(client, {key, value});
}

inline bool removeValue(Client& client, const std::string& key) {
    std::vector<uint8_t> bytes;
    client.remove(key, bytes);
    return confirmedWrite(bytes);
}

} // namespace neroshop
