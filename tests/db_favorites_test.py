"""Exercise the real favorite mutations and GUI write notification hook offline."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
user = (root / "src/core/market/user.cpp").read_text()
unit = r'''
#include "database/database.hpp"
#include "market/user.hpp"
#include "market/cart.hpp"
#define LOGGER_HPP_NEROSHOP
namespace neroshop {
template<class... T> void log_debug(T&&...) {}
template<class... T> void log_info(T&&...) {}
template<class... T> void log_warn(T&&...) {}
template<class... T> void log_error(T&&...) {}
}
#include "database/sqlite3/sqlite3.cpp"

namespace neroshop {
db::Sqlite3* get_client_database() { static db::Sqlite3 db("client.sqlite3"); return &db; }
User::User() : id("buyer") {}
User::~User() = default;
void User::on_order_received() {}
Cart::~Cart() = default;
''' + user[user.index("void User::add_to_favorites("):user.index("void User::renew_account(")] + user[
    user.index("bool User::has_favorited("):user.index("\n}", user.index("bool User::has_favorited(")) + 2
] + r'''
}
using namespace neroshop;
int main() {
    auto db = get_client_database();
    assert(db->execute("CREATE TABLE favorites(user_id TEXT, listing_key TEXT, UNIQUE(user_id,listing_key));"
                       "PRAGMA busy_timeout=20;") == SQLITE_OK);
    static int notifications = 0;
    db::WriteStatus::notify = [](int code) { assert(code == SQLITE_BUSY); ++notifications; };
    int failures = 0;
    for (std::string mode : {"wal", "delete"}) {
        assert(db->get_text("PRAGMA journal_mode=" + mode) == mode);
        struct Buyer : User { using User::load_favorites; } user;
        user.add_to_favorites("keep");
        assert(user.has_favorited("keep"));
        sqlite3* lock = nullptr;
        assert(sqlite3_open("client.sqlite3", &lock) == SQLITE_OK);
        assert(sqlite3_exec(lock, "BEGIN EXCLUSIVE", nullptr, nullptr, nullptr) == SQLITE_OK);
        auto check = [&](bool unchanged, const char* action) {
            bool pass = unchanged && notifications == 1;
            std::cerr << (pass ? "PASS " : "FAIL ") << mode << " " << action
                      << " unchanged=" << unchanged << " notifications=" << notifications << '\n';
            failures += !pass;
            notifications = 0;
        };
        user.add_to_favorites("new");
        check(!user.has_favorited("new"), "locked add");
        user.remove_from_favorites("keep");
        check(user.has_favorited("keep"), "locked remove");
        assert(sqlite3_exec(lock, "ROLLBACK", nullptr, nullptr, nullptr) == SQLITE_OK);
        assert(sqlite3_close(lock) == SQLITE_OK);
        user.load_favorites();
        assert(user.has_favorited("keep") && !user.has_favorited("new"));
        user.remove_from_favorites("keep");
        user.add_to_favorites("new");
        user.load_favorites();
        assert(!user.has_favorited("keep") && user.has_favorited("new") && !notifications);
        user.remove_from_favorites("new");
    }
    return failures != 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "favorites.cpp"
    source.write_text(unit)
    exe = Path(tmp) / "check"
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-Isrc/core",
                    "-Iexternal/json/single_include", str(source), "-lsqlite3", "-o", str(exe)],
                   cwd=root, check=True)
    raise SystemExit(subprocess.run([exe], cwd=tmp).returncode)
