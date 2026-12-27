// c++ -std=c++17 -Isrc tests/market/seller_keys.cpp -lsqlite3 -o seller_keys
#include "gui/seller_keys.hpp"
#include <algorithm>
#include <cassert>

int main(int argc, char **argv) {
    sqlite3* db = nullptr;
    assert(sqlite3_open(":memory:", &db) == SQLITE_OK);
    assert(sqlite3_exec(db, R"SQL(
        CREATE TABLE mappings(search_term TEXT, key TEXT, content TEXT);
        INSERT INTO mappings VALUES
            ('O''Neil','profile','user'),
            ('O''Neil','shirt','listing'),
            ('O''Neil','shirt','listing'),
            ('O''Neil','hat','listing'),
            ('O''Neil','review','seller_rating'),
            ('O''Neil','review','seller_rating'),
            ('O''Neil','wrong-type','product_rating'),
            ('other','other-review','seller_rating'),
            ('other','other-shirt','listing'),
            ('other','other-profile','user'),
            ('','anonymous','listing');
    )SQL", nullptr, nullptr, nullptr) == SQLITE_OK);

    auto keys = neroshop::findSellerKeys(db, "O'Neil");
    assert(keys.user == "profile");
    std::sort(keys.listings.begin(), keys.listings.end());
    assert((keys.listings == std::vector<std::string>{"hat", "shirt"}));
    assert((keys.ratings == std::vector<std::string>{"review"}));
    for (const auto* id : {"", "unknown", "' OR 1=1 --"}) {
        auto none = neroshop::findSellerKeys(db, id);
        assert(none.user.empty() && none.listings.empty() && none.ratings.empty());
    }
    assert(neroshop::findSellerKeys(db, "other").user == "other-profile");
    assert(sqlite3_close(db) == SQLITE_OK); // No active statements remain

    if (argc == 2) {
        // Use the daemon's schema on disk and reopen it from the read-only path.
        assert(sqlite3_open(argv[1], &db) == SQLITE_OK);
        assert(sqlite3_exec(db, R"SQL(
            CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content);
            INSERT INTO mappings VALUES ('other','review','seller_rating'),
                ('shop','user-key','user'), ('shop','item','listing'),
                ('shop','comment','seller_rating'), ('shop','item','listing');
        )SQL", nullptr, nullptr, nullptr) == SQLITE_OK);
        const auto fromDisk = neroshop::readSellerKeys(argv[1], "shop");
        assert(fromDisk.user == "user-key");
        assert((fromDisk.listings == std::vector<std::string>{"item"}));
        assert((fromDisk.ratings == std::vector<std::string>{"comment"}));
        assert(sqlite3_close(db) == SQLITE_OK);
    }
}
