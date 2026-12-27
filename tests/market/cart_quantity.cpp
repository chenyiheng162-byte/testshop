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

    // The stock dropped after the buyer opened the page.
    assert(add("new", 5, 2) == CartError::Ok);
    assert(cart.get_quantity() == 2);
    assert(add("new", 1, 1) == CartError::ItemQuantitySurpassed);
    assert(cart.get_quantity() == 2);
    assert(add("new", 0, 2) == CartError::ItemQuantityNotSpecified);
    assert(add("sold", 1, 0) == CartError::ItemOutOfStock);
    cart.empty();

    // Repeated clicks must respect the seller's limit and the total cart cap.
    assert(add("limited", 2, 20, 3) == CartError::Ok);
    assert(add("limited", 2, 20, 3) == CartError::Ok);
    assert(cart.get_quantity() == 3);
    assert(add("limited", 1, 20, 3) == CartError::ItemQuantitySurpassed);
    assert(add("bulk", 96, 98) == CartError::Ok);
    assert(add("bulk", INT_MAX, 98) == CartError::Ok);
    assert(cart.get_quantity() == Cart::get_max_quantity());
    assert(add("extra", 1, 5) == CartError::Full);
    cart.empty();

    for (int i = 0; i < Cart::get_max_items(); ++i) {
        assert(add(std::to_string(i), 1, 3) == CartError::Ok);
    }
    assert(add("extra", 1, 10) == CartError::Full);
    assert(add("0", 1, 10) == CartError::Ok);
    Cart reopened;
    Buyer::load(reopened);
    assert(reopened.get_quantity() == Cart::get_max_items() + 1);

    cart.empty();
    db.execute("DELETE FROM cart");
    assert(add("created", 1, 4) == CartError::Ok);
    assert(cart.get_id() == db.get_text("SELECT uuid FROM cart"));
    cart.empty();
    assert(db.get_integer("SELECT count(*) FROM cart_item") == 0);
    assert(add("existing", 2, 4) == CartError::Ok);
    db.execute("PRAGMA query_only=ON");
    assert(add("existing", 1, 4) != CartError::Ok);
    assert(add("failed", 1, 4) != CartError::Ok);
    assert(cart.get_quantity() == 2 && !cart.in_cart("failed"));
    listings["mine"] = R"({"metadata":"listing","seller_id":"buyer","quantity":4})";
    assert(cart.add("buyer", "mine", 1) == CartError::SellerAddOwnItem);
}
