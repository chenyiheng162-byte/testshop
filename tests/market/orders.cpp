#include "gui/order_cache.hpp"

#include <cassert>
#include <fstream>
#include <string>
#include <sqlite3.h>
#include <nlohmann/json.hpp>

int main(int argc, char** argv) {
    assert(argc == 2);
    const std::string path = argv[1];
    // A missing cache is normal before the first local put. Do not create it.
    assert(neroshop::readOrders(path, "buyer").empty());
    assert(!std::ifstream(path));

    sqlite3* db = nullptr;
    assert(sqlite3_open(path.c_str(), &db) == SQLITE_OK);
    assert(neroshop::readOrders(path, "buyer").empty());
    const auto exec = [db](const char* sql) {
        assert(sqlite3_exec(db, sql, nullptr, nullptr, nullptr) == SQLITE_OK);
    };
    exec(R"SQL(
        CREATE TABLE hash_table(key TEXT, value TEXT, UNIQUE(key));
        INSERT INTO hash_table VALUES
        ('a', '{"metadata":"order","id":"old","created_at":"2026-01-02T03:04:05Z","customer_id":"buyer","status":"New","total":1.5,"notes":"street address"}'),
        ('b', '{"metadata":"order","id":"other","created_at":"2026-01-02T04:00:00Z","customer_id":"seller","status":"New","total":2.1,"items":[{"seller_id":"buyer"}]}'),
        ('c', '{"metadata":"listing","id":"item","created_at":"2026-01-02T04:00:00Z","customer_id":"buyer","status":"New","total":1.5}'),
        ('d', '{"metadata":"order","customer_id":"buyer"'),
        ('a2', '{"metadata":"order","id":"old","created_at":"2026-01-02T03:04:05Z","customer_id":"buyer","status":"Shipped","total":1.5}'),
        ('e', '{"metadata":"order","id":"new","created_at":"2026-01-02T05:00:00Z","customer_id":"buyer","status":"Pending","total":0}');
    )SQL");

    // Skip malformed summaries individually, including keys with the right owner.
    const nlohmann::json valid{
        {"metadata", "order"}, {"customer_id", "buyer"}, {"id", "invalid"},
        {"created_at", "2026-01-01T00:00:00Z"}, {"status", "Pending"}, {"total", 2.5}
    };
    sqlite3_stmt* insert = nullptr;
    assert(sqlite3_prepare_v2(db, "INSERT INTO hash_table(value) VALUES(?)", -1, &insert, nullptr) == SQLITE_OK);
    const auto add = [insert](const nlohmann::json& value) {
        assert(sqlite3_bind_text(insert, 1, value.dump().c_str(), -1, SQLITE_TRANSIENT) == SQLITE_OK);
        assert(sqlite3_step(insert) == SQLITE_DONE);
        assert(sqlite3_reset(insert) == SQLITE_OK);
    };
    for (const auto* field : {"id", "customer_id", "status", "created_at", "total"}) {
        auto broken = valid;
        broken[field] = nlohmann::json::array();
        add(broken);
    }
    auto negative = valid;
    negative["total"] = -1;
    add(negative);
    assert(sqlite3_finalize(insert) == SQLITE_OK);

    const auto rows = neroshop::readOrders(path, "buyer");
    assert(rows.size() == 2);
    assert(rows[0].id == "new" && rows[0].status == "Pending" && rows[0].total == 0);
    assert(rows[1].id == "old" && rows[1].created_at == "2026-01-02T03:04:05Z" && rows[1].total == 1.5);
    assert(rows[1].status == "Shipped"); // One row per order, even across different keys.
    assert(neroshop::readOrders(path, "").empty());
    assert(neroshop::readOrders(path, "' OR 1=1 --").empty());
    const auto other = neroshop::readOrders(path, "seller");
    assert(other.size() == 1 && other[0].id == "other");

    // A busy cache is not permission to read stale rows from another session.
    exec("BEGIN EXCLUSIVE");
    assert(neroshop::readOrders(path, "buyer").empty());
    exec("ROLLBACK");
    assert(neroshop::readOrders(path, "buyer").size() == 2);
    assert(sqlite3_close(db) == SQLITE_OK);
}
