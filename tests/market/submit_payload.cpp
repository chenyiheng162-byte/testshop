#include "offline_client.hpp"
#include "offline_wallet.hpp"
#include "core/protocol/p2p/serializer.hpp"
#include "core/tools/logger.hpp"
#include "core/tools/timestamp.hpp"
#include <cassert>

namespace neroshop {
std::string timestamp::get_current_utc_timestamp() { return "2026-01-01T00:00:00Z"; }

namespace crypto {
std::string rsa_public_encrypt(const std::string& key, const std::string& text) {
    return key.empty() ? "" : "encrypted-" + text;
}
}
std::string base64_encode(const std::string& bytes) { return bytes; }

std::pair<std::string, std::string> Serializer::serialize(const Object& obj) {
    if (std::holds_alternative<Listing>(obj)) {
        const auto& listing = std::get<Listing>(obj);
        assert(listing.get_seller_id() == "seller" && listing.get_signature() == "test");
        assert(listing.get_id() == "item" && listing.get_product()->get_images().size() == 1);
        return {"listing-key", "listing"};
    }
    const auto& message = std::get<Message>(obj);
    assert(message.sender_id == "encrypted-buyer" && message.recipient_id == "seller");
    assert(message.content == "encrypted-question" && message.signature == "signed");
    return {"message-key", "message"};
}
std::string response;
int puts = 0;
void Client::put(const std::string&, const std::string&, std::vector<uint8_t>& reply) {
    assert(this != Client::get_main_client());
    ++puts;
    reply.assign(response.begin(), response.end());
}
}

int main() {
    using namespace neroshop;
    Logger::instance().set_log_to_file(false);
    Client connection;
    // The seller and wallet can disappear before the worker starts.
    auto listing = [] {
        Wallet wallet;
        Seller seller;
        seller.set_id("seller");
        seller.set_wallet(&wallet);
        Product product("item", "Shirt", "Blue", 0, {}, "", 1, {}, {}, {});
        return seller.prepare_listing(product, 5, 10, "USD", "New", "", 0, {PaymentCoin::XMR},
            {PaymentOption::Escrow}, {DeliveryOption::Shipping}, {ShippingOption::Standard}, {}, {});
    }();
    listing.get_product()->add_image(Image{});
    for (const auto* reply : {"error", "", "ok", "partial", "self"}) {
        response = reply;
        // the record is stored even if fewer nodes than wanted took it
        const bool ok = response == "ok" || response == "partial" || response == "self";
        assert((Seller::publish_listing(connection, listing) == "listing-key") == ok);
        assert(User::submit_message(connection, "buyer", "seller", "question", "key", "signed") == ok);
    }
    assert(!User::submit_message(connection, "buyer", "buyer", "question", "key", "signed"));
    assert(!User::submit_message(connection, "buyer", "seller", "question", "", "signed"));
    assert(!User::submit_message(connection, "buyer", "seller", "question", "key", ""));
    assert(neroshop::puts == 10);
}
