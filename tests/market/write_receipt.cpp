// c++ -std=c++17 -Isrc tests/market/write_receipt.cpp -o write_receipt
#include "core/protocol/p2p/dht_rescode.hpp"
#include <cassert>

// Exercise the receipt policy without generating protobuf or opening a socket.
#define NEROSHOP_USE_PROTOBUF
#define PROTOBUF_HPP_NEROSHOP
namespace neroshop {
struct DhtMessage {
    int result = -1;
    bool ParseFromArray(const void *data, int n) {
        if (n != 1) return false;
        result = *static_cast<const unsigned char *>(data);
        return true;
    }
    bool has_response() const { return result == 0; }
    bool has_error() const { return result > 0; }
    const DhtMessage& error() const { return *this; }
    int code() const { return result; }
};
}

#include "core/market/write_receipt.hpp"

int main() {
    using namespace neroshop;
    assert(writeReceipt({}) == WriteReceipt::Unknown);
    assert(writeReceipt({0, 0}) == WriteReceipt::Unknown);
    assert(writeReceipt({static_cast<uint8_t>(DhtResultCode::StoreFailed)}) == WriteReceipt::Rejected);
    assert(confirmedWrite({0}));
    for (const auto code : {DhtResultCode::StorePartial, DhtResultCode::StoreToSelf})
        assert(confirmedWrite({static_cast<uint8_t>(code)}));
    for (const auto code : {DhtResultCode::NetworkError, DhtResultCode::Timeout})
        assert(writeReceipt({static_cast<uint8_t>(code)}) == WriteReceipt::Unknown);
}
