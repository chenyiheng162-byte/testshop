#pragma once

// What the local daemon says about a "put". It answers with an error also when the value was
// stored, but by fewer nodes than NEROSHOP_DHT_REPLICATION_FACTOR.

#include "../p2p/dht_rescode.hpp"
#include "../rpc/protobuf.hpp"

#include <cstdint>
#include <vector>

namespace neroshop {

enum class PutResult {
    Sent,     // at least one other node has it
    OnlyHere, // nobody else has it yet
    Failed,
    Unknown,  // no answer in time, common over Tor. It may well be sent
};

#if defined(NEROSHOP_USE_PROTOBUF)
inline PutResult put_result(const std::vector<uint8_t>& reply) {
    neroshop::DhtMessage message;
    if(reply.empty() || !message.ParseFromArray(reply.data(), static_cast<int>(reply.size()))) return PutResult::Unknown;
    if(!message.has_error()) return message.has_response() ? PutResult::Sent : PutResult::Unknown;
    if(message.error().code() == static_cast<int>(DhtResultCode::StorePartial)) return PutResult::Sent;
    if(message.error().code() == static_cast<int>(DhtResultCode::StoreToSelf)) return PutResult::OnlyHere;
    return PutResult::Failed;
}
#endif

}
