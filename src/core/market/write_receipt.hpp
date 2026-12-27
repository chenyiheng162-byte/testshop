#pragma once

#include "../protocol/p2p/dht_rescode.hpp"
#include "../protocol/rpc/protobuf.hpp"
#include <cstdint>
#include <vector>

namespace neroshop {

enum class WriteReceipt { Stored, Rejected, Unknown };

inline WriteReceipt writeReceipt(const std::vector<uint8_t>& bytes) {
#ifdef NEROSHOP_USE_PROTOBUF
    DhtMessage reply;
    if (!bytes.empty() && reply.ParseFromArray(bytes.data(), static_cast<int>(bytes.size()))) {
        if (reply.has_response()) return WriteReceipt::Stored;
        if (reply.has_error()) {
            switch (static_cast<DhtResultCode>(reply.error().code())) {
                // The daemon kept the record even though it did not reach enough peers.
                case DhtResultCode::StorePartial:
                case DhtResultCode::StoreToSelf: return WriteReceipt::Stored;
                case DhtResultCode::Timeout:
                case DhtResultCode::NetworkError: return WriteReceipt::Unknown;
                default: return WriteReceipt::Rejected;
            }
        }
    }
#endif
    return WriteReceipt::Unknown;
}

inline bool confirmedWrite(const std::vector<uint8_t>& bytes) {
    return writeReceipt(bytes) == WriteReceipt::Stored;
}

} // namespace neroshop
