"""Offline stock regression. Run with python3 tests/cart/stock_test.py."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
cart = (root / "src/core/market/cart.cpp").read_text()
# Keep the production Cart methods and SQLite wrapper. Replace only the GUI,
# network, file logger and UUID dependencies in a temporary translation unit.
unit = r'''
#include "market/cart.hpp"
#include "database/database.hpp"
#define LOGGER_HPP_NEROSHOP
namespace neroshop {
template<class... T> void log_debug(T&&...) {}
template<class... T> void log_info(T&&...) {}
template<class... T> void log_warn(T&&...) {}
template<class... T> void log_error(T&&...) {}
}
#include "database/sqlite3/sqlite3.cpp"

namespace neroshop {
db::Sqlite3* get_client_database() {
    static db::Sqlite3 db(":memory:");
    return &db;
}
namespace uuid {
std::string generate() { static int next = 0; return "cart-" + std::to_string(++next); }
}
struct DhtScan {};
std::map<std::string, unsigned> stock;
std::vector<std::string> lookups;
static nlohmann::json get_listing_object(const std::string& key, DhtScan* = nullptr) {
    lookups.push_back(key);
    return {{"id", key}, {"seller_id", "seller-" + key}, {"quantity", stock.count(key) ? stock.at(key) : 10}};
}
class Backend {
public:
    static void login(Cart& cart, const std::string& user) { cart.load(user); }
};
''' + cart[cart.index("Cart::Cart()"):cart.index("static nlohmann::json get_listing_object")] + cart[cart.index("void Cart::load("):] + r'''
using namespace neroshop;

int main() {
    int failures = 0;
    auto check = [&](bool ok, const char* what) {
        if(!ok) { std::cerr << "FAIL: " << what << '\n'; ++failures; }
    };
    if(get_client_database()->execute(
        "CREATE TABLE cart(uuid TEXT PRIMARY KEY, user_id TEXT);"
        "CREATE TABLE cart_item(cart_id TEXT REFERENCES cart(uuid), listing_key TEXT,"
        "quantity INTEGER, seller_id TEXT, UNIQUE(cart_id, listing_key));") != SQLITE_OK) return 1;

    auto* db = get_client_database();
    auto saved = [&](const std::string& id, const std::string& key) {
        return db->get_integer_params("SELECT quantity FROM cart_item WHERE cart_id = ?1 AND listing_key = ?2", {id,key});
    };
    if(db->execute("INSERT INTO cart VALUES ('old','alice');"
                   "INSERT INTO cart_item VALUES ('old','a',1,'seller-a'),('old','b',5,'seller-b'),"
                   "('old','c',1,'seller-c'),('old','d',6,'seller-d');") != SQLITE_OK) return 1;
    stock = {{"a",0},{"b",2},{"c",0},{"d",3}};
    Cart old;
    Backend::login(old,"alice");
    check(old.get_contents_count() == 2 && old.get_quantity() == 5 && saved("old","b") == 2 &&
          saved("old","d") == 3, "check the rows after sold-out items");
    check(lookups == std::vector<std::string>({"a","b","c","d"}), "visit each saved listing once");

    Cart full;
    Backend::login(full,"bob");
    for(int i = 0; i < 10; ++i) check(full.add("bob",std::to_string(i)) == CartError::Ok, "first ten");
    check(full.add("bob","0",2) == CartError::Ok && full.get_quantity() == 12, "increase an existing line");
    check(full.add("bob","extra") == CartError::Full, "no eleventh line");
    full.empty();
    Cart again;
    Backend::login(again,"bob");
    check(full.is_empty() && again.is_empty(), "clear a new local cart before logging in again");

    Cart cart;
    Backend::login(cart,"carol");
    stock = {{"bulk",100},{"limited",9}};
    check(cart.add("carol","bulk",95) == CartError::Ok && cart.add("carol","limited",2) == CartError::Ok, "setup");
    stock["limited"] = 1;
    check(cart.add("carol","limited") == CartError::ItemQuantitySurpassed && cart.get_quantity() == 97, "no negative add");
    stock["limited"] = 9;
    check(cart.add("carol","limited",9) == CartError::Ok && cart.get_quantity() == 100 &&
          saved(cart.get_id(),"limited") == 5, "apply stock and cart limits together");
    check(cart.add("carol","bulk") == CartError::Full, "no more than 100");
    Cart first;
    Backend::login(first,"dave");
    check(first.add("dave","limited",12) == CartError::Ok && first.get_quantity() == 9, "first add over stock");
    return failures ? 1 : 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    source = Path(temp) / "cart_test.cpp"
    source.write_text(unit)
    binary = Path(temp) / "cart_test"
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-Isrc/core",
                    "-Iexternal/json/single_include", *shlex.split(os.environ.get("CXXFLAGS", "")),
                    str(source), "-lsqlite3", "-o", str(binary)], cwd=root, check=True)
    raise SystemExit(subprocess.run([str(binary)], cwd=temp).returncode)
