#pragma once

#include "../protocol/p2p/dht_rescode.hpp"
#include "../protocol/rpc/protobuf.hpp"
#include <cstdint>
#include <vector>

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

} // namespace neroshop
