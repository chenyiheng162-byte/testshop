#pragma once

#include <nlohmann/json.hpp>
#include <sqlite3.h>

#include <algorithm>
#include <cmath>
#include <memory>
#include <string>
#include <unordered_set>
#include <vector>

namespace neroshop {

struct OrderSummary {
    std::string id;
    std::string created_at;
    std::string status;
    double total;
};

// Node::cache stores local puts here. The order mappings index order IDs and
// sellers, not buyers. Never probe the network to discover a buyer's orders.
inline std::vector<OrderSummary> readOrders(const std::string& path, const std::string& customerId) {
    if (customerId.empty() || customerId.find('\0') != std::string::npos) return {};

    sqlite3* handle = nullptr;
    int rc = sqlite3_open_v2(path.c_str(), &handle, SQLITE_OPEN_READONLY, nullptr);
    std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db(handle, sqlite3_close);
    if (rc != SQLITE_OK) return {};

    // Wallet addresses appear literally in the serialized JSON. Check the
    // actual customer_id below as the buyer may also appear as a seller.
    sqlite3_stmt* stmt = nullptr;
    rc = sqlite3_prepare_v2(db.get(),
        "SELECT value FROM hash_table WHERE instr(value, ?1) > 0 ORDER BY rowid DESC",
        -1, &stmt, nullptr);
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> query(stmt, sqlite3_finalize);
    if (rc != SQLITE_OK || sqlite3_bind_text(stmt, 1, customerId.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK) return {};

    std::vector<OrderSummary> rows;
    std::unordered_set<std::string> seen;
    while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        const auto* text = sqlite3_column_text(stmt, 0);
        if (!text) continue;
        try {
            const auto order = nlohmann::json::parse(text, text + sqlite3_column_bytes(stmt, 0));
            if (order.at("metadata") != "order" || order.at("customer_id") != customerId) continue;
            OrderSummary row{
                order.at("id").get<std::string>(),
                order.at("created_at").get<std::string>(),
                order.at("status").get<std::string>(),
                order.at("total").get<double>()
            };
            if (row.id.empty() || row.created_at.empty() || row.status.empty()
                || !std::isfinite(row.total) || row.total < 0) continue;
            // Several cache keys may identify the same order. Keep the last inserted.
            if (seen.insert(row.id).second) rows.push_back(std::move(row));
        } catch (const nlohmann::json::exception&) {
            // A corrupt or unrelated record must not hide the other orders.
            continue;
        }
    }
    if (rc != SQLITE_DONE) return {};
    // Serializer uses UTC timestamps in YYYY-MM-DDTHH:MM:SSZ format.
    std::stable_sort(rows.begin(), rows.end(), [](const auto& a, const auto& b) {
        return a.created_at > b.created_at;
    });
    return rows;
}

} // namespace neroshop
