#pragma once

#include "../protocol/p2p/dht_rescode.hpp"
#include "../protocol/rpc/protobuf.hpp"
#include "../protocol/transport/client.hpp"

namespace neroshop {

// A response confirms a write. So do "store partial" and "store to self": the daemon
// reports them as errors, but it has kept the record and republishes it, so sending
// again would only create a duplicate. A timeout leaves the outcome unknown, so
// callers must not retry automatically.
inline bool confirmedWrite(const std::vector<uint8_t>& bytes) {
#ifdef NEROSHOP_USE_PROTOBUF
    DhtMessage reply;
    if (bytes.empty() || !reply.ParseFromArray(bytes.data(), static_cast<int>(bytes.size()))) return false;
    if (reply.has_response()) return true;
    return reply.has_error()
           && (reply.error().code() == static_cast<int>(DhtResultCode::StorePartial)
               || reply.error().code() == static_cast<int>(DhtResultCode::StoreToSelf));
#else
    return false;
#endif
}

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

inline bool putValue(Client& client, const std::string& key, const std::string& value) {
    std::vector<uint8_t> bytes;
    client.put(key, value, bytes);
    return confirmedWrite(bytes);
}

inline bool removeValue(Client& client, const std::string& key) {
    std::vector<uint8_t> bytes;
    client.remove(key, bytes);
    return confirmedWrite(bytes);
}

} // namespace neroshop
