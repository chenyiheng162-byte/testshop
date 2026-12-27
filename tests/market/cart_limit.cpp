#include "cart_fixture.hpp"
#include <climits>

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Cart cart;
    Buyer::load(cart);
    auto add = [&](const std::string& key, int count, int stock, int limit = 0) {
        listings[key] = nlohmann::json{{"metadata","listing"}, {"seller_id","seller"},
            {"quantity",stock}, {"quantity_per_order",limit}}.dump();
        auto result = cart.add("buyer", key, count);
        assert(cart.get_quantity() == db.get_integer("SELECT coalesce(sum(quantity),0) FROM cart_item"));
        assert(cart.get_contents_count() == db.get_integer("SELECT count(*) FROM cart_item"));
        return result;
    };

    assert(add("limited", 2, 20, 3) == CartError::Ok);
    assert(add("limited", 2, 20, 3) == CartError::Ok);
    assert(cart.get_quantity() == 3);
    assert(add("limited", 1, 20, 3) == CartError::ItemQuantitySurpassed);
    assert(add("limited", 1, 20, 1) == CartError::ItemQuantitySurpassed);
    assert(cart.get_quantity() == 3);
    assert(add("bulk", 96, 110) == CartError::Ok);
    assert(add("bulk", INT_MAX, 110) == CartError::Ok);
    assert(cart.get_quantity() == Cart::get_max_quantity());
    assert(add("extra", 1, 5) == CartError::Full);
    cart.empty();

    assert(add("one", 10, 8, 2) == CartError::Ok);
    assert(cart.get_quantity() == 2);
    for (int i = 1; i < Cart::get_max_items(); ++i) {
        assert(add(std::to_string(i), 1, 3) == CartError::Ok);
    }
    assert(add("extra", 1, 10) == CartError::Full);
    assert(add("1", 1, 10) == CartError::Ok);
    Cart reopened;
    Buyer::load(reopened);
    assert(reopened.get_quantity() == Cart::get_max_items() + 2);
}
