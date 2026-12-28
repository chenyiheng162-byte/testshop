#pragma once

#include <nlohmann/json.hpp>
#include <sqlite3.h>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace neroshop {

// Private to the reader. Close the key scan before waiting for any IPC replies.
class MessageDatabase {
    std::unique_ptr<sqlite3, decltype(&sqlite3_close)> db{nullptr, sqlite3_close};

    std::vector<std::string> select(const char* sql, const std::string& argument) {
        sqlite3_stmt* raw = nullptr;
        int rc = sqlite3_prepare_v2(db.get(), sql, -1, &raw, nullptr);
        std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)> statement(raw, sqlite3_finalize);
        if (rc != SQLITE_OK || sqlite3_bind_text(raw, 1, argument.c_str(), -1, SQLITE_TRANSIENT) != SQLITE_OK)
            throw std::runtime_error("Could not prepare inbox query");
        std::vector<std::string> result;
        while ((rc = sqlite3_step(raw)) == SQLITE_ROW) {
            auto text = sqlite3_column_text(raw, 0);
            if (text && *text) result.emplace_back(reinterpret_cast<const char*>(text));
        }
        if (rc != SQLITE_DONE) throw std::runtime_error("Could not read inbox");
        return result;
    }

public:
    explicit MessageDatabase(const std::string& file) {
        sqlite3* raw = nullptr;
        int rc = sqlite3_open_v2(file.c_str(), &raw, SQLITE_OPEN_READONLY, nullptr);
        db.reset(raw);
        if (rc != SQLITE_OK) throw std::runtime_error("Could not open inbox");
        sqlite3_busy_timeout(raw, 5000);
    }

    auto keys(const std::string& account) {
        return select("SELECT DISTINCT key FROM mappings WHERE search_term = ?1 AND content = 'message'", account);
    }

    std::string displayName(const std::string& sender) {
        auto name = select("SELECT search_term FROM mappings WHERE key = "
                           "(SELECT key FROM mappings WHERE search_term = ?1 AND content = 'user' LIMIT 1) "
                           "AND LENGTH(search_term) <= 30 AND content = 'user' LIMIT 1", sender);
        return name.empty() ? sender : name.front();
    }
};

// The page owns the queue. The worker only borrows it to publish a completed row.
class MessageInbox {
public:
    struct Row {
        std::string key, content, sender, name, timestamp;
        bool verified;
    };
    struct Batch {
        std::vector<Row> rows;
        bool done, failed;
    };

    explicit MessageInbox(std::string account) : account(std::move(account)) {}
    ~MessageInbox() { if (interrupt) interrupt(); }
    const std::string account;
    std::function<void()> interrupt;

    Batch take() {
        std::lock_guard<std::mutex> lock(mutex);
        Batch batch{};
        while (!rows.empty() && batch.rows.size() < 32) {
            batch.rows.push_back(std::move(rows.front()));
            rows.pop_front();
        }
        batch.done = finished && rows.empty();
        batch.failed = failed;
        return batch;
    }

    void finish(bool error) {
        std::lock_guard<std::mutex> lock(mutex);
        finished = true;
        failed = error;
    }

    template<class Read, class Decode, class Verify>
    static void load(std::weak_ptr<MessageInbox> target, const std::string& file, const std::string& account,
                     Read read, Decode decode, Verify verify,
                     std::function<std::string(MessageDatabase&, const std::string&)> lookup =
                         &MessageDatabase::displayName) {
        try {
            if (target.expired()) return;
            MessageDatabase database(file);
            std::unordered_map<std::string, std::string> names;
            for (const auto& key : database.keys(account)) {
                if (target.expired()) return;
                std::string value = read(key);
                if (target.expired()) return;
                if (value.empty()) continue;
                try {
                    nlohmann::json object = nlohmann::json::parse(value, nullptr, false);
                    if (!object.is_object() || object.value("metadata", "") != "message" ||
                        object.at("recipient_id") != account) continue;
                    const auto timestamp = object.at("timestamp").get<std::string>();
                    const auto signature = object.at("signature").get<std::string>();
                    auto [content, sender] = decode(object.at("content").get<std::string>(),
                                                    object.at("sender_id").get<std::string>());
                    if (sender.empty() || content.empty()) continue;
                    bool verified = verify(content, sender, signature);
                    auto [name, inserted] = names.try_emplace(sender, sender);
                    if (inserted) {
                        try { name->second = lookup(database, sender); }
                        catch (const std::runtime_error&) { /* Keep the address as the display name. */ }
                    }
                    auto page = target.lock();
                    if (!page || page->account != account) return;
                    std::lock_guard<std::mutex> lock(page->mutex);
                    page->rows.push_back({key, std::move(content), std::move(sender), name->second, timestamp, verified});
                } catch (const std::exception&) {
                    // A bad record must not hide the rest of the inbox.
                    continue;
                }
            }
            if (auto page = target.lock()) page->finish(false);
        } catch (const std::exception&) {
            if (auto page = target.lock()) page->finish(true);
        }
    }

private:
    std::mutex mutex;
    std::deque<Row> rows;
    bool finished = false;
    bool failed = false;
};

} // namespace neroshop
