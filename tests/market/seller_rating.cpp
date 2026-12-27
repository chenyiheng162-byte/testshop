// c++ -std=c++17 -Isrc -isystem external/json/single_include tests/market/seller_rating.cpp -lsqlite3 -o seller_rating
#include "core/market/seller_rating.hpp"

#include <cassert>
#include <chrono>
#include <cstdio>
#include <filesystem>

using neroshop::SellerRatingRequest;

int main() {
    namespace fs = std::filesystem;
    const auto directory = fs::temp_directory_path() / ("rating-" + std::to_string(
        std::chrono::steady_clock::now().time_since_epoch().count()));
    assert(fs::create_directory(directory));
    const auto path = (directory / "data.sqlite3").string();
    sqlite3 *db = nullptr;
    assert(sqlite3_open(path.c_str(), &db) == SQLITE_OK);
    assert(sqlite3_exec(db, "CREATE TABLE mappings(search_term, content, key);"
        "INSERT INTO mappings VALUES ('other','seller_rating','wrong-seller'),"
        "('shop','message','wrong-content'),('shop','seller_rating','a'),"
        "('shop','seller_rating','a'),('shop','seller_rating','b');",
        nullptr, nullptr, nullptr) == SQLITE_OK);
    assert(sqlite3_close(db) == SQLITE_OK);

    int reads = 0;
    auto read = [&](const std::string& key, std::string& value) {
        ++reads;
        assert(key == "a" || key == "b");
        value = nlohmann::json{{"metadata", "seller_rating"}, {"seller_id", "shop"},
            {"rater_id", key}, {"comments", "old"}, {"signature", "old signature"}}.dump();
        return true;
    };
    SellerRatingRequest update{"b", "shop", 1, "new", "signature"};
    assert(update.lookup(path, read));
    assert(update.key == "b");
    assert(update.previous.at("comments") == "old");

    reads = 0;
    SellerRatingRequest first{"new", "shop", 1, "new", "signature"};
    assert(first.lookup(path, read) && first.key.empty() && reads == 2);
    SellerRatingRequest self{"shop", "shop", 1, "new", "signature"};
    assert(!self.lookup(path, read) && reads == 2);

    // An incomplete lookup must not turn an edit into a second rating.
    SellerRatingRequest missing{"b", "shop", 1, "new", "signature"};
    assert(!missing.lookup(path, [](const auto&, auto&) { return false; }));
    assert(!missing.lookup(path, [](const auto&, auto& out) { out = "{"; return true; }));
    assert(!missing.lookup(path, [](const auto&, auto& out) {
        out = R"({"metadata":"seller_rating","seller_id":"elsewhere","rater_id":"b"})";
        return true;
    }));
    assert(std::remove(path.c_str()) == 0);
    assert(!missing.lookup(path, read) && !fs::exists(path));
    assert(fs::remove(directory));
}
