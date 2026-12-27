#pragma once

#include <nlohmann/json.hpp>
#include <sqlite3.h>

#include <memory>
#include <mutex>
#include <stdexcept>
#include <optional>
#include <string>
#include <vector>

namespace neroshop::inbox {

// Use a private connection on the worker. The GUI database wrapper also has
// connection-wide query state which must not be shared with a worker.
using Database = std::unique_ptr<sqlite3, decltype(&sqlite3_close)>;
inline Database open(const std::string& file) {
    sqlite3* db = nullptr;
    const int rc = sqlite3_open_v2(file.c_str(), &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_PRIVATECACHE, nullptr);
    Database result(db, sqlite3_close);
    if (rc != SQLITE_OK) result.reset();
    else sqlite3_busy_timeout(db, 5000);
    return result;
}

inline std::vector<std::string> select(sqlite3* db, const char* sql, const std::string& id) {
    if (!db || id.empty()) return {};
    sqlite3_stmt* stmt = nullptr;
    if (sqlite3_prepare_v2(db, sql, -1, &stmt, nullptr) != SQLITE_OK) return {};
    std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> query(stmt, sqlite3_finalize);
    if (sqlite3_bind_text(stmt, 1, id.data(), static_cast<int>(id.size()), SQLITE_TRANSIENT) != SQLITE_OK) return {};
    std::vector<std::string> values;
    int rc;
    while ((rc = sqlite3_step(stmt)) == SQLITE_ROW) {
        const auto* text = sqlite3_column_text(stmt, 0);
        if (text && *text) values.emplace_back(reinterpret_cast<const char*>(text));
    }
    if (rc != SQLITE_DONE) return {};
    return values;
}

inline std::vector<std::string> keys(sqlite3* db, const std::string& userId) {
    return select(db, "SELECT DISTINCT key FROM mappings WHERE search_term = ?1 AND content = 'message'", userId);
}

inline std::string displayName(sqlite3* db, const std::string& senderId) {
    auto names = select(db, "SELECT search_term FROM mappings WHERE content = 'user' AND LENGTH(search_term) <= 30 "
                           "AND key = (SELECT key FROM mappings WHERE search_term = ?1 AND content = 'user' LIMIT 1) LIMIT 1",
                        senderId);
    return names.empty() ? std::string() : names.front();
}

struct Message {
    std::string content, sender, timestamp;
    bool verified;
};

// Creating a wallet to check signatures takes about a second, so every batch
// and page shares the first one. A failed creation is tried again next time.
template<class Wallet>
class Verifier {
public:
    template<class Make, class Check>
    bool check(Make make, Check check) {
        std::scoped_lock lock(mutex);
        if (!wallet) wallet = make();
        if (!wallet) throw std::runtime_error("Cannot verify messages");
        return check(*wallet);
    }

private:
    std::mutex mutex;
    std::unique_ptr<Wallet> wallet;
};

// A failed read says nothing about whether the mapping is obsolete. Leave
// its key intact and let the next visit retry it.
template<class Decrypt, class Verify>
std::optional<Message> read(const std::string& value, const std::string& userId, Decrypt decrypt, Verify verify) {
    try {
        const auto json = nlohmann::json::parse(value, nullptr, false);
        if (!json.is_object() || json.value("metadata", "") != "message" ||
            userId.empty() || json.value("recipient_id", "") != userId) return {};
        const auto timestamp = json.at("timestamp").get<std::string>();
        const auto signature = json.at("signature").get<std::string>();
        auto [content, sender] = decrypt(json.at("content").get<std::string>(), json.at("sender_id").get<std::string>());
        if (content.empty() || sender.empty()) return {};
        const bool verified = verify(content, sender, signature);
        return Message{std::move(content), std::move(sender), timestamp, verified};
    } catch (const std::exception&) {
        return {};
    }
}

} // namespace neroshop::inbox
