// Build with C++17, -pthread and -lsqlite3. Use a private, locked database.
#include "../src/gui/seller_keys.hpp"

#include <atomic>
#include <chrono>
#include <filesystem>
#include <future>
#include <iostream>

using namespace std::chrono_literals;

int main() {
    const auto path = std::filesystem::absolute("seller-cancel-test.sqlite3");
    if (std::filesystem::exists(path)) return 1;
    sqlite3 *db = nullptr;
    if (sqlite3_open(path.string().c_str(), &db) != SQLITE_OK) return 1;
    if (sqlite3_exec(db, "CREATE TABLE mappings(search_term, key, content);"
                         "INSERT INTO mappings VALUES('seller', 'a', 'listing');"
                         "BEGIN EXCLUSIVE;", nullptr, nullptr, nullptr) != SQLITE_OK) return 1;
    std::atomic_bool cancelled{false};
    auto reader = std::async(std::launch::async, [&] {
        return neroshop::readSellerKeys(path.string(), "seller", cancelled);
    });
    const bool waiting = reader.wait_for(100ms) == std::future_status::timeout;
    cancelled = true;
    const bool stopped = reader.wait_for(1s) == std::future_status::ready;
    sqlite3_exec(db, "ROLLBACK", nullptr, nullptr, nullptr);
    const auto result = reader.get();
    sqlite3_close(db);
    cancelled = false;
    const auto next = neroshop::readSellerKeys(path.string(), "seller", cancelled);
    std::filesystem::remove(path);
    if (!waiting || !stopped || !result.listings.empty() || next.listings != std::vector<std::string>{"a"}) {
        std::cerr << "A cancelled seller query must stop before the lock is released and leave the next query alone\n";
        return 1;
    }
    std::cout << "Seller lookup stopped while locked and the next lookup succeeded\n";
}
