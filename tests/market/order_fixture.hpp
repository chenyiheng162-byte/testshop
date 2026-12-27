#pragma once

#include "cart_fixture.hpp"
#include <deque>
#include "core/price_api/currency_converter.hpp"
#include "core/protocol/p2p/serializer.hpp"
#include "core/tools/timestamp.hpp"

namespace neroshop {
// Capture the actual order at the serialization boundary. No wallet or HTTP.
User::~User() = default;
void User::on_order_received() {}
std::string timestamp::get_current_utc_timestamp() { return "2026-01-01T00:00:00Z"; }
std::string load_json() { return R"({"preferred_currency":"USD"})"; }

inline std::map<std::string, double> rates = {{"XMR", 1.0}, {"USD", 200.0}};
inline std::map<std::string, int> lookups;
double Converter::get_xmr_price(const std::string& currency) {
    ++lookups[currency];
    return rates[currency];
}
double Converter::convert_to_xmr(double amount, const std::string& currency) {
    return amount / get_xmr_price(currency);
}
bool Converter::is_supported_currency(const std::string& code) { return rates.count(code); }
Currency Converter::get_currency_enum(const std::string& code) {
    return code == "XMR" ? Currency::XMR : Currency::USD;
}
std::string Converter::get_currency_sign(const std::string&) { return "$"; }
double Converter::get_price(Currency from, Currency to) {
    return from == to ? 1.0 : rates.at("USD");
}

inline std::vector<Order> sent;
inline std::deque<std::string> put_replies;
std::pair<std::string, std::string> Serializer::serialize(const Object& object) {
    sent.push_back(std::get<Order>(object));
    return {"key", sent.back().get_id()};
}
void Client::put(const std::string&, const std::string&, std::vector<uint8_t>& reply) {
    const std::string result = put_replies.empty() ? "ok" : put_replies.front();
    if (!put_replies.empty()) put_replies.pop_front();
    reply.assign(result.begin(), result.end());
}

inline void line(const std::string& key, double price, const std::string& currency,
                 int quantity = 1, const std::string& seller = "seller") {
    listings[key] = nlohmann::json{{"metadata","listing"}, {"seller_id",seller},
        {"product",{{"name",key}}}, {"quantity",100}, {"price",price}, {"currency",currency}}.dump();
    int rc = get_client_database()->execute_params(
        "INSERT INTO cart_item(cart_id,listing_key,quantity,seller_id) VALUES ('cart',?1,?2,?3)",
        {key, std::to_string(quantity), seller});
    assert(rc == SQLITE_OK);
}
} // namespace neroshop
