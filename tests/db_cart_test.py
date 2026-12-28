"""Run Cart with the real SQLite wrapper and offline listing replies."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
cart = (root / "src/core/market/cart.cpp").read_text()
backend = (root / "src/gui/backend.cpp").read_text()
node = (root / "src/core/protocol/p2p/node.cpp").read_text()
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
db::Sqlite3* get_database() { static db::Sqlite3 db("node.sqlite3"); return &db; }
db::Sqlite3* get_client_database() { static db::Sqlite3 db("client.sqlite3"); return &db; }
struct Node {
    std::mutex announce_mutex;
    std::vector<std::string> announce_log;
    int cache(const std::string&, const std::string&);
};
namespace uuid { std::string generate() { return "new"; } }
struct DhtScan {};
static unsigned stock = 8;
static nlohmann::json get_listing_object(const std::string& key, DhtScan* = nullptr) {
    return {{"id", key}, {"seller_id", "shop"}, {"quantity", stock}};
}
class Backend {
public:
    static void initializeDatabase();
    static void load(Cart& cart) { cart.load("alice"); }
};
''' + backend[backend.index('void neroshop::Backend::initializeDatabase'):backend.index('std::string neroshop::Backend::getDatabaseHash')].replace('neroshop::Backend::', 'Backend::') + node[node.index("int Node::cache("):node.index("void Node::purge(")] + cart[
    cart.index("Cart::Cart()"):cart.index("static nlohmann::json get_listing_object")
] + cart[cart.index("void Cart::load("):] + r'''
using namespace neroshop;
int main() {
    int failures = 0;
    auto check = [&](bool ok, const char* name) {
        std::cerr << (ok ? "PASS " : "FAIL ") << name << '\n';
        failures += !ok;
    };
    Node node;
    auto db = get_database();
    // The daemon now creates the cache before accepting writes.
    assert(db->execute("CREATE TABLE hash_table(key TEXT, value TEXT, UNIQUE(key));") == SQLITE_OK);
    assert(node.cache("k", "original"));
    auto limit = [](db::Sqlite3* db) {
        int pages = db->get_integer("PRAGMA page_count");
        assert(db->get_integer("PRAGMA max_page_count=" + std::to_string(pages)) == pages);
    };
    limit(db);
    std::string large(1024*1024, 'x');
    bool stored = node.cache("k", large);
    check(!stored && db->get_error().first == SQLITE_FULL && node.announce_log.size() == 1 &&
          db->get_text("SELECT value FROM hash_table") == "original", "failed upsert is not announced");
    db = get_client_database();
    assert(db->execute("PRAGMA max_page_count=2") == SQLITE_OK);
    bool failed = false;
    try { Backend::initializeDatabase(); } catch (const std::runtime_error&) { failed = true; }
    check(failed && sqlite3_get_autocommit(db->get_handle()) && !db->table_exists("favorites"),
          "failed initialization rolls back");
    assert(db->execute("PRAGMA max_page_count=4096") == SQLITE_OK);
    Backend::initializeDatabase();
    assert(db->execute("INSERT INTO cart VALUES('old','alice');"
                       "INSERT INTO cart_item(cart_id,listing_key,quantity,seller_id) VALUES('old','k',1,'shop')") == SQLITE_OK);
    Backend::initializeDatabase();
    Cart cart;
    Backend::load(cart);
    limit(db);
    std::ostringstream messages;
    auto saved = std::cout.rdbuf(messages.rdbuf());
    auto result = cart.add("alice", large);
    check(result != CartError::Ok && db->get_error().first == SQLITE_FULL &&
          cart.get_quantity() == 1, "full cart database");
    assert(db->execute("PRAGMA query_only=ON") == SQLITE_OK);
    check(cart.add("alice","k",1) != CartError::Ok && cart.get_quantity() == 1, "failed update");
    check(cart.add("alice","k",9) != CartError::Ok && cart.get_quantity() == 1, "failed capped update");
    cart.empty();
    check(cart.get_quantity() == 1, "failed clear");
    stock = 0;
    Cart sold;
    Backend::load(sold);
    check(sold.get_quantity() == 1, "failed sold-out delete");
    stock = 8;
    std::cout.rdbuf(saved);
    Cart other;
    check(other.add("bob","k") != CartError::Ok && other.is_empty(), "failed cart creation");
    assert(db->execute("PRAGMA query_only=OFF") == SQLITE_OK);
    Cart again;
    Backend::load(again);
    check(again.get_quantity() == 1 && again.add("alice","k") == CartError::Ok &&
          again.get_quantity() == 2, "reload and retry");
    return failures != 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    source = Path(temp) / "write.cpp"
    source.write_text(unit)
    binary = Path(temp) / "check"
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-Isrc/core",
                    "-Iexternal/json/single_include", str(source), "-lsqlite3", "-o", str(binary)],
                   cwd=root, check=True)
    raise SystemExit(subprocess.run([str(binary)], cwd=temp).returncode)
