#include "cart_fixture.hpp"
#include <climits>

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Cart cart;
    Buyer::load(cart);
    auto add = [&](nlohmann::json listing, int n = 1) {
        listing["metadata"] = "listing";
        listings["key"] = listing.dump();
        return cart.add("buyer", "key", n);
    };
    for (auto stock : {R"("4")", "null", "-1", "0.5", "4294967297"}) {
        assert(add({{"quantity", nlohmann::json::parse(stock)}, {"seller_id", "seller"}}) ==
               CartError::ItemOutOfStock);
    }
    assert(add({{"quantity", 4}}) == CartError::ItemOutOfStock);
    assert(add({{"quantity", 4}, {"seller_id", false}}) == CartError::ItemOutOfStock);
    assert(add({{"quantity", 4}, {"seller_id", ""}}) == CartError::ItemOutOfStock);
    assert(add({{"quantity", 4}, {"seller_id", "buyer"}}) == CartError::SellerAddOwnItem);
    assert(cart.is_empty() && db.get_integer("SELECT count(*) FROM cart_item") == 0);

    nlohmann::json good{{"quantity", INT_MAX}, {"seller_id", "seller"}, {"product", {{"name", nullptr}}}};
    assert(add(good) == CartError::Ok);
    assert(add({{"quantity", 4}, {"seller_id", "other"}}) == CartError::ItemOutOfStock);
    assert(cart.get_quantity() == 1 && db.get_integer("SELECT quantity FROM cart_item") == 1);

    for (const auto* qty : {"2147483647", "4294967297", "-1"}) {
        assert(db.execute_params("UPDATE cart_item SET quantity=?1", {qty}) == SQLITE_OK);
        assert(add(good, INT_MAX) == CartError::Missing);
        assert(cart.get_quantity() == 1);
    }
    assert(db.execute("UPDATE cart_item SET quantity=1") == SQLITE_OK);
    assert(add(good, INT_MAX) == CartError::Ok);
    assert(cart.get_quantity() == Cart::get_max_quantity());
    assert(db.get_integer("SELECT quantity FROM cart_item") == Cart::get_max_quantity());
}
