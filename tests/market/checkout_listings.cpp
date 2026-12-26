#include "order_fixture.hpp"

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Cart cart;
    line("first", 10, "USD");
    line("second", 20, "USD", 2);
    Buyer::load(cart);
    const auto good = listings;
    auto reject = [&](const std::string& key, const std::string& reply) {
        listings = good;
        listings[key] = reply;
        bool threw = false;
        try {
            Order().create_order(cart, "");
        } catch (const std::exception& error) {
            std::cerr << error.what() << '\n';
            threw = true;
        }
        assert(sent.empty());
        assert(!threw && removed.empty());
        assert(cart.get_quantity() == 3);
        assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 3);
    };

    reject("second", "");
    reject("first", "error");
    reject("second", "{");
    reject("second", R"({"metadata":"message"})");
    reject("first", R"({"metadata":"listing"})");
    auto changed = nlohmann::json::parse(good.at("second"));
    auto missing_price = changed;
    missing_price.erase("price");
    reject("second", missing_price.dump());
    changed["seller_id"] = "different";
    reject("second", changed.dump());
    changed["seller_id"] = "seller";
    // A saved cart can predate a seller limit or contain repeated additions.
    changed["quantity_per_order"] = 1;
    reject("second", changed.dump());
    changed["quantity_per_order"] = "unknown";
    reject("second", changed.dump());
    changed.erase("quantity_per_order");
    changed["quantity"] = 1;
    reject("second", changed.dump());

    listings = good;
    changed["quantity"] = 2;
    changed["quantity_per_order"] = 2;
    listings["second"] = changed.dump();
    Order().create_order(cart, "");
    assert(sent.size() == 1 && sent.front().get_items().size() == 2);
    assert(cart.is_empty());

    sent.clear();
    line("a", 1, "USD");
    line("b", 2, "USD", 1, "other");
    line("c", 3, "USD", 2, "other");
    Buyer::load(cart);
    auto third = nlohmann::json::parse(listings["c"]);
    third["quantity_per_order"] = 1;
    listings["c"] = third.dump();
    Order().create_order(cart, "");
    assert(sent.empty() && cart.get_quantity() == 4);
    listings["c"].clear();
    Order().create_order(cart, "");
    assert(sent.empty() && cart.get_quantity() == 4);
}
