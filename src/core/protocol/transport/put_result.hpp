#pragma once

#include "../p2p/dht_rescode.hpp"
#include "../rpc/protobuf.hpp"
#include <cstdint>
#include <vector>

namespace neroshop {

// The daemon also uses Error for a successful local save with too few replicas.
inline bool write_confirmed(const std::vector<uint8_t>& reply) {
#if defined(NEROSHOP_USE_PROTOBUF)
    DhtMessage message;
    if(reply.empty() || !message.ParseFromArray(reply.data(), static_cast<int>(reply.size()))) return false;
    if(message.has_response()) return true;
    if(!message.has_error()) return false;
    const auto code = static_cast<DhtResultCode>(message.error().code());
    return code == DhtResultCode::StorePartial || code == DhtResultCode::StoreToSelf;
#else
    return false;
#endif
}

}
