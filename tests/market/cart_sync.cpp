#include "cart_fixture.hpp"

using namespace neroshop;

int main() {
    auto& db = cart_database();
    Cart cart;
    Buyer::load(cart);
    listings["one"] = listings["two"] = R"({"metadata":"listing","seller_id":"seller","quantity":6})";
    assert(cart.add("buyer", "one", 2) == CartError::Ok);
    assert(db.execute("PRAGMA query_only=ON") == SQLITE_OK);
    assert(cart.add("buyer", "one", 1) == CartError::Missing);
    assert(cart.add("buyer", "one", 5) == CartError::Missing);
    assert(cart.add("buyer", "two", 1) == CartError::Missing);
    assert(!cart.in_cart("two") && cart.get_quantity() == 2);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 2);
    assert(db.execute("PRAGMA query_only=OFF") == SQLITE_OK);

    // Another session edited the same row since this cart was loaded.
    assert(db.execute("UPDATE cart_item SET quantity=4") == SQLITE_OK);
    assert(cart.add("buyer", "one", 1) == CartError::Missing);
    assert(cart.get_quantity() == 2);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 4);
    assert(db.execute("UPDATE cart_item SET quantity=2") == SQLITE_OK);
    assert(cart.add("buyer", "one", 1) == CartError::Ok);
    assert(cart.get_quantity() == 3);
    assert(db.get_integer("SELECT sum(quantity) FROM cart_item") == 3);

    cart.empty();
    assert(db.execute("DELETE FROM cart; PRAGMA query_only=ON") == SQLITE_OK);
    assert(cart.add("buyer", "one", 1) == CartError::Missing);
    assert(cart.is_empty());
    assert(db.execute("PRAGMA query_only=OFF") == SQLITE_OK);
    assert(cart.add("buyer", "one", 1) == CartError::Ok);
    assert(cart.get_id() == db.get_text("SELECT uuid FROM cart"));
    cart.empty();
    assert(db.get_integer("SELECT count(*) FROM cart_item") == 0);
}
