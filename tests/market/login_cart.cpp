#include "login_client.hpp"
#include "core/database/database.hpp"
#include "core/market/cart.hpp"
#include "core/tools/logger.hpp"

#include <cassert>
#include <thread>

namespace neroshop {
static db::Sqlite3* shared_db = nullptr;
db::Sqlite3* get_client_database() {
    if (!shared_db) throw std::logic_error("unexpected shared database");
    return shared_db;
}

// Cart grants Buyer and Seller access to the same login path.
class Buyer {
public:
    static void restore(Cart& cart, db::Sqlite3& database, const std::string& user) {
        cart.load(user, &database);
    }
};
}

int main() {
    using namespace neroshop;
    Logger::instance().set_log_to_file(false);
    db::Sqlite3 gui(":memory:");
    db::Sqlite3::get_select(); // clear PRAGMAs
    assert(gui.execute("SELECT 'gui' AS owner") == SQLITE_OK);
    Cart cart;
    db::Sqlite3 database;
    std::thread worker([&] {
        assert(database.open(":memory:"));
        assert(database.execute(
            "CREATE TABLE cart(uuid TEXT PRIMARY KEY, user_id TEXT);"
            "CREATE TABLE cart_item(cart_id TEXT, listing_key TEXT, quantity INTEGER, seller_id TEXT);"
            "INSERT INTO cart VALUES('cart', 'buyer'),('other','guest');"
            "INSERT INTO cart_item VALUES('cart','offline',4,'seller'),('cart','bad',4,'seller'),"
            "('cart','sold',4,'seller'),('cart','reduced',4,'seller'),('other','offline',4,'seller');"
        ) == SQLITE_OK);
        // No client and no replies available until login has returned.
        Buyer::restore(cart, database, "buyer");
        assert(cart.in_cart("sold") && cart.get_quantity() == 16);
    });
    worker.join();
    // Connection setup in the worker should not append PRAGMAs to the GUI's rows.
    assert(db::Sqlite3::get_select() == R"([{"owner":"gui"}])");
    shared_db = &database;
    const auto sold = R"({"metadata":"listing","quantity":0})";
    replies = {{"offline", ""}, {"bad", "{"}, {"sold", sold},
               {"reduced", R"({"metadata":"listing","quantity":2})"}};
    const auto checks = cart.stock_checks();
    assert(checks.size() == 4);
    for (const auto& check : checks) {
        const auto& key = check->key;
        assert(cart.apply_stock(check, replies.at(key)) == (key == "sold" || key == "reduced"));
    }
    assert(!cart.in_cart("sold") && cart.get_quantity() == 10);
    assert(database.get_integer("SELECT COUNT(*) FROM cart_item WHERE cart_id = 'cart'") == 3);
    assert(database.get_integer("SELECT SUM(quantity) FROM cart_item WHERE cart_id = 'cart'") == 10);

    // Same listing, seller and quantity in a different account.
    const auto old_account = cart.stock_checks();
    Buyer::restore(cart, database, "guest");
    auto pending = cart.stock_checks().at(0);
    for (const auto& check : old_account) {
        if (check->key == "offline") assert(!cart.apply_stock(check, sold));
    }
    Buyer::restore(cart, database, "guest"); // Log out and back into the same account.
    const auto current = cart.stock_checks().at(0);
    assert(!cart.apply_stock(pending, sold));
    assert(cart.get_quantity() == 4);

    Client client;
    shared_client = &client;
    replies["offline"] = R"({"metadata":"listing","quantity":8,"seller_id":"seller"})";
    assert(cart.add("guest", "offline", 1) == CartError::Ok);
    assert(!cart.apply_stock(current, sold));
    assert(cart.get_quantity() == 5);

    // Checkout invalidates pending checks even before the ordered rows disappear.
    pending = cart.stock_checks().at(0);
    cart.invalidate_stock_checks();
    assert(!cart.apply_stock(pending, sold));
    pending = cart.stock_checks().at(0);
    cart.empty();
    assert(cart.add("guest", "offline", 5) == CartError::Ok);
    assert(!cart.apply_stock(pending, sold));
    assert(cart.get_quantity() == 5);

    // A checkout worker may have already updated SQLite before its UI callback.
    pending = cart.stock_checks().at(0);
    assert(database.execute("UPDATE cart_item SET quantity=2 WHERE cart_id='other'") == SQLITE_OK);
    assert(!cart.apply_stock(pending, sold));
    assert(cart.get_quantity() == 5);
    assert(database.get_integer("SELECT quantity FROM cart_item WHERE cart_id='other'") == 2);
}
