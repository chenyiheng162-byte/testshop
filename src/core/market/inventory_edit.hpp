#pragma once

#include "../wallet/wallet.hpp"
#include <nlohmann/json.hpp>
#include <optional>

namespace neroshop {

// The caller keeps wallet access on the owner thread, between the read and
// the write. An absent quantity means delisting, not a stock count of zero.
inline bool prepareInventoryEdit(std::string& value, const Wallet& wallet,
                                 std::optional<int> quantity, const std::string& updated) {
    auto listing = nlohmann::json::parse(value, nullptr, false);
    if (!listing.is_object() || listing["metadata"] != "listing" ||
        !listing["id"].is_string() ||
        !listing["signature"].is_string()) return false;
    const auto owner = wallet.get_primary_address();
    if (owner.empty() || listing["seller_id"] != owner) return false;
    const auto id = listing["id"].get<std::string>();
    if (id.empty() || !wallet.verify_message(id, listing["signature"].get<std::string>())) return false;
    if (quantity) {
        auto signature = wallet.sign_message(id, monero_message_signature_type::SIGN_WITH_SPEND_KEY);
        if (signature.empty()) return false;
        listing["quantity"] = *quantity;
        listing["signature"] = signature;
        listing["last_updated"] = updated;
        value = listing.dump();
    }
    return true;
}

} // namespace neroshop
