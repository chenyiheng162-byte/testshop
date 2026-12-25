#pragma once

#include "../../database/sqlite3/sqlite3.hpp"
#include "../../tools/logger.hpp"

#include <algorithm> // std::all_of
#include <cstdint>
#include <ctime> // std::time
#include <mutex>
#include <string>
#include <utility> // std::pair
#include <vector>

namespace neroshop {

inline constexpr int PEER_STORE_MAX_PEERS    = 20;           // For each network type. If all of them are offline, trying them takes 20 ping timeouts
inline constexpr int64_t PEER_STORE_MAX_AGE  = 30 * 86400;   // Measured in seconds
inline constexpr int64_t PEER_STORE_TIME_STEP = 3600;        // last_seen is rounded down to the hour, the exact time is nobody's business

// Remembers the nodes that have answered us, so that we can rejoin the network when no seed node is online
class PeerStore {
public:
    explicit PeerStore(db::Sqlite3& database) : database(database) {
        const std::string create = "CREATE TABLE IF NOT EXISTS known_peers(network TEXT NOT NULL, address TEXT NOT NULL, "
            "port INTEGER NOT NULL, last_seen INTEGER NOT NULL, PRIMARY KEY(network, address));";
        database.execute(create);

        // Start over if the table has other columns than expected
        sqlite3_stmt * stmt = nullptr;
        int result = sqlite3_prepare_v2(database.get_handle(), "SELECT network, address, port, last_seen FROM known_peers;", -1, &stmt, nullptr);
        sqlite3_finalize(stmt);
        if (result == SQLITE_ERROR) {
            database.execute("DROP TABLE IF EXISTS known_peers;");
            database.execute(create);
        }
    }

    // Only call this for a node that has just answered. Addresses that we have merely been told about do not belong here
    void save(const std::string& network, const std::string& address, uint16_t port, int64_t now = std::time(nullptr)) {
        if (!is_valid(network, address, port)) return;
        std::lock_guard<std::mutex> lock(mutex);

        const std::string last_seen = std::to_string(now - now % PEER_STORE_TIME_STEP);
        if (database.execute_params("INSERT OR REPLACE INTO known_peers (network, address, port, last_seen) VALUES (?1, ?2, ?3, ?4);",
            { network, address, std::to_string(port), last_seen }) != SQLITE_OK) return;

        // Clean up here and nowhere else: we are connected now, so losing old entries cannot leave us without any peers.
        // A last_seen in the future comes from a wrong clock and would stay at the top forever
        database.execute_params("DELETE FROM known_peers WHERE last_seen < CAST(?1 AS INTEGER) OR last_seen > CAST(?2 AS INTEGER);",
            { std::to_string(now - PEER_STORE_MAX_AGE), std::to_string(now + 86400) });
        database.execute_params("DELETE FROM known_peers WHERE network = ?1 AND rowid NOT IN (SELECT rowid FROM known_peers "
            "WHERE network = ?1 ORDER BY last_seen DESC, rowid DESC LIMIT " + std::to_string(PEER_STORE_MAX_PEERS) + ");", { network });
    }

    // Most recently seen first
    std::vector<std::pair<std::string, uint16_t>> load(const std::string& network) {
        std::lock_guard<std::mutex> lock(mutex);
        std::vector<std::pair<std::string, uint16_t>> peers;

        const std::string command = "SELECT address, port FROM known_peers WHERE network = ?1 ORDER BY last_seen DESC, rowid DESC LIMIT " + std::to_string(PEER_STORE_MAX_PEERS) + ";";
        sqlite3_stmt * stmt = nullptr;
        if (sqlite3_prepare_v2(database.get_handle(), command.c_str(), -1, &stmt, nullptr) != SQLITE_OK) {
            log_error("PeerStore: {}", sqlite3_errmsg(database.get_handle()));
            return peers;
        }
        sqlite3_bind_text(stmt, 1, network.c_str(), -1, SQLITE_TRANSIENT);
        while (sqlite3_step(stmt) == SQLITE_ROW) {
            const char * address = reinterpret_cast<const char *>(sqlite3_column_text(stmt, 0));
            int64_t port = sqlite3_column_int64(stmt, 1);
            if (address && is_valid(network, address, port)) { // The file may have been damaged or edited
                peers.emplace_back(address, static_cast<uint16_t>(port));
            }
        }
        sqlite3_finalize(stmt);
        return peers;
    }

    // Deletes all entries and overwrites them in the database file and its write-ahead log
    void clear() {
        std::lock_guard<std::mutex> lock(mutex);
        database.execute("PRAGMA secure_delete = ON;");
        database.execute("DELETE FROM known_peers;");
        database.execute("PRAGMA wal_checkpoint(TRUNCATE);");
    }

    static bool is_valid(const std::string& network, const std::string& address, int64_t port) {
        if (port < 1 || port > 65535) return false;
        if (network == "I2P") return is_base32(address, 52, ".b32.i2p");
        if (network == "Tor") return is_base32(address, 56, ".onion");
        return false;
    }
private:
    static bool is_base32(const std::string& address, size_t length, const std::string& suffix) {
        return address.size() == length + suffix.size() && address.compare(length, std::string::npos, suffix) == 0 &&
            std::all_of(address.begin(), address.begin() + length, [](char c) { return (c >= 'a' && c <= 'z') || (c >= '2' && c <= '7'); });
    }

    db::Sqlite3& database;
    std::mutex mutex;
};

}
