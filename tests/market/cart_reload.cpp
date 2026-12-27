#include "cart_fixture.hpp"

using namespace neroshop;

int main() {
    auto& db = cart_database();
    auto seed = [&](const std::string& key, const std::string& reply) {
        listings[key] = reply;
        const int rc = db.execute_params("INSERT INTO cart_item(cart_id,listing_key,quantity,seller_id)"
                                         " VALUES ('cart', ?1, 4, 'seller')", {key});
        assert(rc == SQLITE_OK);
    };
    auto saved = [&](const std::string& key) {
        return db.get_integer_params("SELECT quantity FROM cart_item WHERE listing_key = ?1", {key});
    };

    Cart cart;
    seed("offline", R"({"metadata":"listing","quantity":"0"})");
    Buyer::load(cart);
    assert(saved("offline") == 4 && cart.get_quantity() == 4);

    listings["offline"].clear();
    seed("busy", "error");
    seed("truncated", "{");
    seed("unknown", R"({"metadata":"listing"})");
    seed("invalid", R"({"metadata":"listing","quantity":-1})");
    seed("fraction", R"({"metadata":"listing","quantity":1.5})");
    seed("sold", R"({"metadata":"listing","quantity":0})");
    seed("sold-too", R"({"metadata":"listing","quantity":0})");
    seed("reduced", R"({"metadata":"listing","quantity":2,"product":{}})");
    Buyer::load(cart);
    assert(removed.empty());
    assert(saved("busy") == 4 && saved("truncated") == 4 && saved("unknown") == 4);
    assert(!cart.in_cart("sold") && !cart.in_cart("sold-too"));
    assert(db.get_integer("SELECT count(*) FROM cart_item") == 7);
    assert(saved("invalid") == 4 && saved("fraction") == 4);
    assert(saved("reduced") == 2);
    assert(cart.get_contents_count() == 7 && cart.get_quantity() == 26);

    listings["offline"] = R"({"metadata":"listing","quantity":1})";
    Cart reopened;
    Buyer::load(reopened);
    assert(saved("offline") == 1 && reopened.get_quantity() == 23);

    // A successful statement can still leave the saved quantity unchanged.
    assert(db.execute("CREATE TRIGGER ignore_adjustment BEFORE UPDATE ON cart_item"
                      " BEGIN SELECT RAISE(IGNORE); END;") == SQLITE_OK);
    listings["busy"] = R"({"metadata":"listing","quantity":2})";
    Buyer::load(reopened);
    assert(saved("busy") == 4 && reopened.get_quantity() == 23);
    assert(db.execute("DROP TRIGGER ignore_adjustment") == SQLITE_OK);

    assert(db.execute("PRAGMA query_only=ON") == SQLITE_OK);
    listings["offline"] = R"({"metadata":"listing","quantity":0})";
    Buyer::load(reopened);
    assert(reopened.in_cart("offline") && reopened.get_quantity() == 23);
    assert(saved("offline") == 1 && saved("busy") == 4);
}
