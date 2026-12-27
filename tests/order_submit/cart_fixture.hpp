#pragma once

#include "offline_client.hpp"
#include "core/database/database.hpp"
#include "core/market/cart.hpp"
#include "core/tools/logger.hpp"
#include <cassert>

namespace neroshop {
db::Sqlite3* get_client_database() {
    static db::Sqlite3 db(":memory:");
    return &db;
}

// Cart grants Buyer the same access to login-time loading as Seller.
class Buyer {
public:
    static void forgetId(Cart& cart) { cart.set_id(""); }
    static void load(Cart& cart) { cart.load("buyer"); }
};

inline db::Sqlite3& cart_database() {
    Logger::instance().set_log_to_file(false);
    auto& db = *get_client_database();
    const auto result = db.execute(
        "CREATE TABLE cart(uuid TEXT PRIMARY KEY, user_id TEXT);"
        "CREATE TABLE cart_item(id INTEGER PRIMARY KEY, cart_id TEXT REFERENCES cart(uuid),"
        "listing_key TEXT, quantity INTEGER, seller_id TEXT, UNIQUE(cart_id, listing_key));"
        "INSERT INTO cart VALUES('cart', 'buyer');");
    assert(result == SQLITE_OK);
    return db;
}
} // namespace neroshop
