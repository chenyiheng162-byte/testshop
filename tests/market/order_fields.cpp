// Build with -ftrivial-auto-var-init=pattern to expose any omitted initializers.
#include "core/protocol/p2p/serializer.hpp"
#include "core/tools/timestamp.hpp"
#include <nlohmann/json.hpp>
#include <cassert>

namespace neroshop {
std::string load_json() { return {}; }
namespace timestamp {
std::string get_current_utc_timestamp() { return "2026-01-01T00:00:00Z"; }
std::string get_utc_timestamp_after_duration(int, const std::string&) { return "2028-01-01T00:00:00Z"; }
}
}

int main() {
    using namespace neroshop;
    const Order order{"id", timestamp::get_current_utc_timestamp(), OrderStatus::New, "buyer",
        0.75, 0, 0, 0.75, PaymentOption::Escrow, PaymentCoin::XMR, DeliveryOption::Shipping,
        "", {{"listing", 2, "seller"}}};
    const auto encoded = Serializer::serialize(order);
    const auto payload = nlohmann::json::parse(encoded.second);
    std::cout << encoded.second << std::endl;
    const auto decoded = Serializer::deserialize(encoded);
    assert(decoded && std::holds_alternative<Order>(*decoded));
    const auto& restored = std::get<Order>(*decoded);
    assert(payload.at("payment_method") == "Crypto");
    assert(payload.at("payment_coin") == "XMR");
    assert(payload.at("shipping_option") == "Standard");
    assert(restored.get_payment_method() == PaymentMethod::Crypto);
    assert(restored.get_payment_coin() == PaymentCoin::XMR);
    assert(restored.get_total() == order.get_total());
    assert(restored.get_items().at(0).quantity == 2);
    assert(Serializer::serialize(restored) == encoded);
    const Order empty;
    assert(empty.get_payment_method() == PaymentMethod::Crypto);
}
