// A cart can hold listings priced in different currencies, so each currency has
// to be converted at its own rate. No network, wallet or daemon is used.
// From the repository root:
//
//   c++ -std=c++17 -DFMT_HEADER_ONLY -ffunction-sections -Isrc \
//     -Iexternal/json/single_include -Iexternal/fmt/include -Iexternal/lua/src \
//     -Iexternal/stduuid -Iexternal/stduuid/include \
//     -include tests/market/offline_client.hpp tests/market/order_totals.cpp \
//     src/core/market/cart.cpp src/core/market/order.cpp \
//     src/core/database/sqlite3/sqlite3.cpp -Wl,--gc-sections -lcrypto -lsqlite3
//
// (on macOS use -Wl,-dead_strip and point -I/-L at OpenSSL)
#include "offline_client.hpp"
#include "core/database/database.hpp"
#include "core/market/cart.hpp"
#include "core/market/order.hpp"
#include "core/price_api/currency_converter.hpp"
#include "core/protocol/p2p/serializer.hpp"
#include "core/tools/logger.hpp"
#include "core/tools/string.hpp"
#include "core/tools/timestamp.hpp"

#include <cmath>
#include <iostream>

namespace neroshop {
db::Sqlite3* get_client_database() {
    static db::Sqlite3 db(":memory:");
    return &db;
}
// Cart::load is only open to logged-in users.
class Buyer {
public:
    static void load(Cart& cart) { cart.load("buyer"); }
};

// 1 XMR = ? currency
static const std::map<std::string, double> rates = {{"XMR", 1.0}, {"USD", 200.0}, {"EUR", 160.0}};
static bool xmr_rate_fails = false;
double Converter::convert_to_xmr(double amount, const std::string& currency) {
    // A failed lookup gives a rate of 0, as in get_price.
    if (xmr_rate_fails && currency == "XMR") return amount / 0.0;
    return amount / rates.at(string_tools::upper(currency));
}
bool Converter::is_supported_currency(const std::string& code) { return rates.count(code); }
Currency Converter::get_currency_enum(const std::string& code) {
    return code == "XMR" ? Currency::XMR : Currency::USD;
}
std::string Converter::get_currency_sign(const std::string&) { return "$"; }
double Converter::get_price(Currency from, Currency to) { return from == to ? 1.0 : 200.0; }

User::~User() = default;
void User::on_order_received() {}
std::string timestamp::get_current_utc_timestamp() { return "2026-01-01T00:00:00Z"; }
std::string load_json() { return R"({"preferred_currency":"USD"})"; }

// Keep the orders that would have been sent to the network.
static std::vector<Order> sent;
std::pair<std::string, std::string> Serializer::serialize(const Object& object) {
    sent.push_back(std::get<Order>(object));
    return {"key", "value"};
}
void Client::put(const std::string&, const std::string&, std::vector<uint8_t>&) {}
} // namespace neroshop

using namespace neroshop;

struct Line { const char* seller; double price; const char* currency; int quantity; };

static std::vector<Order> place_order(const std::vector<Line>& lines) {
    auto* db = get_client_database();
    db->execute("DELETE FROM cart_item");
    int i = 0;
    for (const auto& line : lines) {
        const auto key = "item" + std::to_string(i++);
        listings[key] = nlohmann::json{{"metadata", "listing"}, {"seller_id", line.seller},
            {"product", {{"name", key}}}, {"quantity", 100}, {"price", line.price},
            {"currency", line.currency}}.dump();
        db->execute_params("INSERT INTO cart_item(cart_id,listing_key,quantity,seller_id) "
                           "VALUES ('cart',?1,?2,?3)",
                           {key, std::to_string(line.quantity), line.seller});
    }
    Cart cart;
    Buyer::load(cart);
    sent.clear();
    Order().create_order(cart, "");
    return sent;
}

static int failures = 0;
static void check(const char* name, double got, double expected) {
    const bool ok = std::fabs(got - expected) < 1e-9;
    failures += !ok;
    std::cerr << (ok ? "ok   " : "FAIL ") << name << ": expected " << expected
              << ", got " << got << '\n';
}
static void check_order(const char* name, const std::vector<Line>& lines, double expected) {
    const auto orders = place_order(lines);
    if (orders.size() != 1) { check(name, -1, expected); return; }
    check((std::string(name) + ", subtotal").c_str(), orders[0].get_subtotal(), expected);
    check((std::string(name) + ", total").c_str(), orders[0].get_total(), expected);
}

int main() {
    Logger::instance().set_log_to_file(false);
    Logger::instance().set_level(LogLevel::Error);
    get_client_database()->execute(
        "CREATE TABLE cart(uuid TEXT PRIMARY KEY, user_id TEXT);"
        "CREATE TABLE cart_item(id INTEGER PRIMARY KEY, cart_id TEXT, listing_key TEXT,"
        "quantity INTEGER, seller_id TEXT);"
        "INSERT INTO cart VALUES('cart', 'buyer');");

    // 100 USD = 0.5 XMR, 40 EUR = 0.25 XMR
    check_order("USD then EUR", {{"a", 50, "USD", 2}, {"a", 40, "EUR", 1}}, 0.75);
    check_order("EUR then USD", {{"a", 40, "EUR", 1}, {"a", 50, "USD", 2}}, 0.75);
    check_order("USD then XMR", {{"a", 50, "USD", 2}, {"a", 0.25, "XMR", 1}}, 0.75);
    check_order("one currency", {{"a", 50, "USD", 2}, {"a", 10, "USD", 5}}, 0.75);

    // XMR prices need no rate.
    xmr_rate_fails = true;
    check_order("XMR, no XMR rate", {{"a", 0.25, "XMR", 1}, {"a", 50, "USD", 2}}, 0.75);
    xmr_rate_fails = false;

    // Two sellers are split into two orders.
    const auto orders = place_order({{"a", 50, "USD", 2}, {"a", 40, "EUR", 1}, {"b", 10, "USD", 5}});
    check("two sellers, order count", orders.size(), 2);
    for (const auto& order : orders) {
        const bool first = order.get_items().front().seller_id == "a";
        check(first ? "seller a" : "seller b", order.get_total(), first ? 0.75 : 0.25);
    }
    return failures != 0;
}
