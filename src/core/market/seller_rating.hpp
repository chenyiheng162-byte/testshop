#pragma once

#include "rating.hpp"
#include <nlohmann/json.hpp>
#include <sqlite3.h>
#include <memory>
#include <vector>

namespace neroshop {

class Client;
class PendingWrite;
class Wallet;

// Only values cross the two worker boundaries. The wallet stays on its owner thread.
struct SellerRatingRequest {
    SellerRating rating;
    std::string key;
    nlohmann::json previous;
    std::string value;

    SellerRatingRequest(const std::string& rater, const std::string& seller, int score,
                        const std::string& comments, const std::string& signature)
        : rating{{rater, comments, signature}, seller, score > 0 ? 1u : 0u} {}

    template<class Read>
    bool lookup(const std::string& path, Read read) {
        if (rating.seller_id.empty() || rating.rater_id.empty() || rating.seller_id == rating.rater_id)
            return false;

        std::vector<std::string> keys;
        {
            // Never use the GUI's database handle or keep a read lock while waiting for IPC.
            sqlite3 *db = nullptr;
            const int status = sqlite3_open_v2(path.c_str(), &db, SQLITE_OPEN_READONLY, nullptr);
            std::unique_ptr<sqlite3, decltype(&sqlite3_close)> connection(db, sqlite3_close);
            if (status != SQLITE_OK || sqlite3_busy_timeout(db, 5000) != SQLITE_OK) return false;
            sqlite3_stmt *stmt = nullptr;
            const char *sql = "SELECT DISTINCT key FROM mappings WHERE search_term = ?1 AND content = 'seller_rating'";
            if (sqlite3_prepare_v2(db, sql, -1, &stmt, nullptr) != SQLITE_OK) return false;
            std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> query(stmt, sqlite3_finalize);
            if (sqlite3_bind_text(stmt, 1, rating.seller_id.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK)
                return false;
            int rc;
            while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
                const auto *text = reinterpret_cast<const char *>(sqlite3_column_text(stmt, 0));
                if (text && *text) keys.emplace_back(text);
            }
            if (rc != SQLITE_DONE) return false;
        }

        // If a key couldn't be read it might be our own rating. Don't accidentally
        // publish another one, but continue looking for a known edit target.
        bool complete = true;
        for (const auto& candidate : keys) {
            std::string bytes;
            if (!read(candidate, bytes)) {
                complete = false;
                continue;
            }
            auto data = nlohmann::json::parse(bytes, nullptr, false);
            if (!data.is_object() || data["metadata"] != "seller_rating" ||
                data["seller_id"] != rating.seller_id || !data["rater_id"].is_string()) {
                complete = false;
                continue;
            }
            if (data["rater_id"] != rating.rater_id) continue;
            if (!data["comments"].is_string() || !data["signature"].is_string()) return false;
            key = candidate;
            previous = std::move(data);
            return true;
        }
        return complete;
    }

    bool prepare(const Wallet& wallet);
    bool send(Client& client, PendingWrite *write = nullptr) const;
};

} // namespace neroshop
