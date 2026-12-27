#include "cart_fixture.hpp"
using namespace neroshop;

int main() {
    auto& db = cart_database();
    Cart cart;
    Buyer::load(cart);
    auto add = [&](const std::string& key, const std::string& name, int qty) {
        listings[key] = nlohmann::json{{"metadata","listing"}, {"product",{{"name",name}}},
            {"quantity",10}, {"seller_id","seller"}}.dump();
        assert(cart.add("buyer", key, qty) == CartError::Ok);
    };
    add("one", "Tea", 3);
    add("two", "Coffee", 2);
    assert(cart.get_contents_count() == 2);
    const auto online = listings;
    listings.clear(); // Any attempted network lookup now throws.
    assert(db.execute("INSERT INTO cart VALUES ('other-cart','other');"
                      "INSERT INTO cart_item(cart_id,listing_key,quantity,seller_id) "
                      "VALUES('other-cart','one',3,'seller')") == SQLITE_OK);
    auto check = [&](int n) {
        assert(cart.get_quantity() == n);
        assert(db.get_integer("SELECT coalesce(sum(quantity), 0) FROM cart_item WHERE cart_id='cart'") == n);
        assert(db.get_integer("SELECT quantity FROM cart_item WHERE cart_id='other-cart'") == 3);
    };
    cart.remove("buyer", "one", 1);
    check(4);
    cart.remove("other", "one", 1);
    cart.remove("buyer", "one", 0);
    cart.remove("buyer", "one", -1);
    cart.remove("buyer", "one", 3);
    cart.remove("buyer", "missing", 1);
    check(4);
    assert(db.execute("PRAGMA query_only=ON") == SQLITE_OK);
    cart.remove("buyer", "one", 1);
    cart.remove("buyer", "two", 2);
    check(4);
    assert(db.execute("PRAGMA query_only=OFF") == SQLITE_OK);
    cart.remove("buyer", "one", 2);
    check(2);
    assert(!cart.in_cart("one") && cart.in_cart("two"));
    listings = online;
    Cart reopened;
    Buyer::load(reopened);
    assert(reopened.get_quantity() == 2 && reopened.get_contents_count() == 1);
    assert(db.execute("UPDATE cart_item SET quantity=3 WHERE cart_id='cart'") == SQLITE_OK);
    reopened.remove("buyer", "two", 2); // stale quantity must not delete the newer row
    assert(reopened.get_quantity() == 2);
    assert(db.get_integer("SELECT quantity FROM cart_item WHERE cart_id='cart'") == 3);
    Cart refreshed;
    Buyer::load(refreshed);
    refreshed.remove("buyer", "two", 3);
    assert(refreshed.is_empty());
    // A newly registered user adds an item before the next login.
    Cart fresh;
    listings = online;
    assert(fresh.add("buyer", "one", 3) == CartError::Ok);
    listings.clear();
    fresh.remove("other", "one", 3);
    assert(fresh.get_quantity() == 3);
    fresh.remove("buyer", "one", 3);
    assert(fresh.is_empty());
    assert(db.get_integer("SELECT count(*) FROM cart_item WHERE cart_id='cart'") == 0);
}
