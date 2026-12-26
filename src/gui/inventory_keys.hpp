#pragma once

#include <sqlite3.h>

#include <memory>
#include <string>
#include <vector>

namespace neroshop {

struct InventoryKeys {
    std::vector<std::string> keys;
    std::string error;
};

// A private, read-only snapshot. Do not keep a statement or the application's
// database handle open while waiting for listing values from the daemon.
inline InventoryKeys readInventoryKeys(const std::string& path, const std::string& sellerId) {
    sqlite3 * db = nullptr;
    const int opened = sqlite3_open_v2(path.c_str(), &db, SQLITE_OPEN_READONLY, nullptr);
    std::unique_ptr<sqlite3, decltype(&sqlite3_close)> connection(db, sqlite3_close);
    if(opened != SQLITE_OK || sqlite3_busy_timeout(db, 5000) != SQLITE_OK) {
        return {{}, sqlite3_errmsg(db)};
    }

    const char * sql = "SELECT DISTINCT key FROM mappings WHERE search_term = ?1 AND content = 'listing'";
    sqlite3_stmt * stmt = nullptr;
    const int prepared = sqlite3_prepare_v2(db, sql, -1, &stmt, nullptr);
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> statement(stmt, sqlite3_finalize);
    if(prepared != SQLITE_OK ||
       sqlite3_bind_text(stmt, 1, sellerId.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK) {
        return {{}, sqlite3_errmsg(db)};
    }

    InventoryKeys result;
    int rc;
    while((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        if(sqlite3_column_type(stmt, 0) == SQLITE_NULL) continue; // COUNT(DISTINCT key) ignores NULL
        const auto * key = reinterpret_cast<const char *>(sqlite3_column_text(stmt, 0));
        if(!key) return {{}, sqlite3_errmsg(db)};
        result.keys.emplace_back(key, sqlite3_column_bytes(stmt, 0));
    }
    if(rc != SQLITE_DONE) return {{}, sqlite3_errmsg(db)};
    return result;
}

}
