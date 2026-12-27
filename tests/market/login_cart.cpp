#include "login_client.hpp"
#include "core/database/database.hpp"
#include "core/market/cart.hpp"
#include "core/tools/logger.hpp"

#include <cassert>
#include <thread>

namespace neroshop {
db::Sqlite3* get_client_database() { throw std::logic_error("unexpected shared database"); }

// Cart grants Buyer and Seller access to the same login path.
class Buyer {
public:
    static void restore(Cart& cart, db::Sqlite3& database, Client& client) {
        cart.load("buyer", &database, &client);
    }
};
}

int main() {
    using namespace neroshop;
    Logger::instance().set_log_to_file(false);
    db::Sqlite3 gui(":memory:");
    db::Sqlite3::get_select(); // clear PRAGMAs
    assert(gui.execute("SELECT 'gui' AS owner") == SQLITE_OK);
    std::thread worker([] {
        db::Sqlite3 database(":memory:");
        Client client;
        Cart cart;
        assert(database.execute(
            "CREATE TABLE cart(uuid TEXT PRIMARY KEY, user_id TEXT);"
            "CREATE TABLE cart_item(cart_id TEXT, listing_key TEXT, quantity INTEGER, seller_id TEXT);"
            "INSERT INTO cart VALUES('cart', 'buyer');"
            "INSERT INTO cart_item VALUES('cart','offline',4,'seller'),('cart','bad',4,'seller'),"
            "('cart','sold',4,'seller'),('cart','reduced',4,'seller'),('other','ignored',4,'seller');"
        ) == SQLITE_OK);
        replies = {{"offline", ""}, {"bad", "{"},
                   {"sold", R"({"metadata":"listing","quantity":0})"},
                   {"reduced", R"({"metadata":"listing","quantity":2})"}};
        Buyer::restore(cart, database, client);
        assert(!cart.in_cart("sold") && cart.get_quantity() == 10);
        assert(database.get_integer("SELECT COUNT(*) FROM cart_item WHERE cart_id = 'cart'") == 3);
        replies["offline"] = R"({"metadata":"listing","quantity":1})";
        replies["bad"] = "error";
        Buyer::restore(cart, database, client);
        assert(cart.get_contents_count() == 3 && cart.get_quantity() == 7);
        assert(database.get_integer("SELECT SUM(quantity) FROM cart_item WHERE cart_id = 'cart'") == 7);
    });
    worker.join();
    // Connection setup in the worker should not append PRAGMAs to the GUI's rows.
    assert(db::Sqlite3::get_select() == R"([{"owner":"gui"}])");
}
