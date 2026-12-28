"""Run account code without Qt, a wallet or the daemon. Uses SQLite in memory."""
import os
from pathlib import Path
import subprocess
import tempfile
from offline import common

root = Path(__file__).resolve().parents[2]
user = (root / "src/core/market/user.cpp").read_text()
ratings = user[user.rfind('\n', 0, user.index('User::rate_seller(')) + 1:user.index('// account-related stuff here')]

program = common + r'''
#include "market/user.hpp"
#include "market/cart.hpp"
#include "market/rating.hpp"
namespace neroshop {
struct Wallet {};
}
#include "database/sqlite3/sqlite3.cpp"
namespace neroshop {
db::Sqlite3* get_database() { static db::Sqlite3 db(":memory:"); return &db; }
namespace timestamp {
std::string get_current_utc_timestamp() { return "now"; }
}
User::User() : wallet(nullptr), id("buyer") {}
User::~User() = default;
void User::on_order_received() {}
Cart::~Cart() = default;
void User::set_wallet(const Wallet* w) { wallet = const_cast<Wallet*>(w); }
''' + ratings + r'''
}
int main() {
    using namespace neroshop;
    int failures = 0;
    auto check = [&](bool ok, const char* label) {
        if(!ok) { ++failures; std::cerr << "FAIL " << label << '\n'; }
    };
    auto* db = get_database();
    if(db->execute("CREATE TABLE mappings(key TEXT,search_term TEXT,content TEXT);"
                   "INSERT INTO mappings VALUES ('s','seller','seller_rating'),('p','item','product_rating');") != SQLITE_OK) return 1;
    Wallet wallet;
    User user;
    user.set_wallet(&wallet);
    auto* client = Client::get_main_client();
    auto closed = [&] { return !sqlite3_next_stmt(db->get_handle(),nullptr); };
    for(auto code : {DhtResultCode::Success, DhtResultCode::StoreFailed, DhtResultCode::StorePartial, DhtResultCode::StoreToSelf}) {
        client->reply = {static_cast<uint8_t>(code)};
        const bool saved = code != DhtResultCode::StoreFailed;
        check(user.rate_seller("seller",1,"new") == saved, "edit reply");
        check(closed(), "seller statement");
        check(user.rate_seller("other",1,"new") == saved, "new reply");
        check(user.rate_item("item",4,"new") == saved, "product reply");
        check(closed(), "product statement");
    }
    client->reply.clear();
    check(!user.rate_seller("seller",1,"new") && closed(), "empty reply");
    client->reply = {255};
    check(!user.rate_seller("seller",1,"new") && closed(), "bad reply");
    client->readable = false;
    client->reply = {0};
    auto before = client->writes;
    check(!user.rate_seller("seller",1,"new") && closed(), "failed lookup");
    check(!user.rate_seller("buyer",1,"new") && client->writes == before, "self rating");
    return failures != 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    binary = Path(temp) / "account"
    subprocess.run([os.environ.get("CXX","c++"), "-std=c++17", "-Isrc/core", "-Iexternal/json/single_include",
                    "-x", "c++", "-", "-lsqlite3", "-o", str(binary)], input=program, text=True, cwd=root, check=True)
    raise SystemExit(subprocess.run([str(binary)], cwd=temp).returncode)
