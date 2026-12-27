#pragma once

#include "write_receipt.hpp"
#include "../protocol/transport/client.hpp"
#include <utility>

namespace neroshop {

// Keep the exact signed record until the caller handles the receipt. Signing
// again can produce a different key even when the form has not changed.
class PendingWrite {
public:
    bool sent() const { return !record.first.empty(); }
    const std::string& key() const { return record.first; }

    bool send(Client& client, std::pair<std::string, std::string> data) {
        if (sent()) return check(client);
        if (data.first.empty() || data.second.empty()) return false;
        record = std::move(data);
        std::vector<uint8_t> bytes;
        client.put(record.first, record.second, bytes);
        const auto receipt = writeReceipt(bytes);
        if (receipt == WriteReceipt::Rejected) record = {};
        accepted = receipt == WriteReceipt::Stored;
        return accepted;
    }

    bool check(Client& client) {
#ifdef NEROSHOP_USE_PROTOBUF
        if (!accepted && sent()) {
            std::vector<uint8_t> bytes;
            client.get(record.first, bytes);
            DhtMessage reply;
            if (bytes.empty() || !reply.ParseFromArray(bytes.data(), static_cast<int>(bytes.size()))
                    || !reply.has_response()) return false;
            const auto& data = reply.response().response().data();
            const auto value = data.find("value");
            accepted = value != data.end() && value->second == record.second;
        }
#endif
        return accepted;
    }

private:
    std::pair<std::string, std::string> record;
    bool accepted = false;
};

} // namespace neroshop
