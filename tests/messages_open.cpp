// c++ -std=c++17 -Iexternal/json/include tests/messages_open.cpp -lsqlite3 -pthread
// Run in an empty temporary directory. No wallet or network is used.
#include <sqlite3.h>
#include <nlohmann/json.hpp>
#include <cassert>
#include <chrono>
#include <filesystem>
#include <future>
#include <iostream>
#include <thread>
#if __has_include("../src/gui/message_inbox.hpp")
#include "../src/gui/message_inbox.hpp"
#endif

using namespace std::chrono;
using Clock = steady_clock;
using Json = nlohmann::json;
static int elapsed(Clock::time_point start) {
    return duration_cast<milliseconds>(Clock::now() - start).count();
}

int main() {
    const char* file = "inbox.sqlite3";
    if (std::filesystem::exists(file)) return 2;
    sqlite3* db = nullptr;
    assert(sqlite3_open(file, &db) == SQLITE_OK);
    assert(sqlite3_exec(db, "CREATE TABLE mappings(search_term TEXT, key TEXT, content TEXT);"
        "WITH RECURSIVE seq(n) AS (VALUES(0) UNION ALL SELECT n+1 FROM seq WHERE n<999)"
        "INSERT INTO mappings SELECT 'alice',n,'message' FROM seq;"
        "INSERT INTO mappings VALUES('alice','0','message'),('bob','other','message');"
        "WITH RECURSIVE seq(n) AS (VALUES(0) UNION ALL SELECT n+1 FROM seq WHERE n<17)"
        "INSERT INTO mappings SELECT 'sender-address-longer-than-thirty-'||n,'user-'||n,'user' FROM seq;"
        "INSERT INTO mappings SELECT 'Name '||substr(key,6),key,'user' FROM mappings WHERE content='user';",
        nullptr, nullptr, nullptr) == SQLITE_OK);

    auto read = [](const std::string& key) {
        std::this_thread::sleep_for(microseconds(500)); // Simulated per-message latency
        int i = std::stoi(key);
        return Json{{"metadata","message"},{"recipient_id","alice"},{"content",key},
                    {"sender_id","sender-address-longer-than-thirty-" + std::to_string(i % 20)},
                    {"timestamp",std::to_string((i * 71) % 1000)},{"signature","test"}}.dump();
    };
    auto decode = [](const std::string& text, const std::string& sender) {
        return std::make_pair("text " + text, sender);
    };
    auto verify = [](const std::string& text, const std::string&, const std::string& signature) {
        return signature == "test" && text != "text 0";
    };
    // Same key scan and simulated operations as the worker, run synchronously.
    auto start = Clock::now();
    sqlite3_stmt* stmt = nullptr;
    assert(sqlite3_prepare_v2(db, "SELECT DISTINCT key FROM mappings WHERE search_term='alice' AND content='message'",
                              -1, &stmt, nullptr) == SQLITE_OK);
    std::vector<std::string> expected;
    while (sqlite3_step(stmt) == SQLITE_ROW) {
        auto value = Json::parse(read(reinterpret_cast<const char*>(sqlite3_column_text(stmt, 0))));
        auto pair = decode(value.at("content"), value.at("sender_id"));
        verify(pair.first, pair.second, value.at("signature"));
        expected.push_back(pair.first);
    }
    assert(expected.size() == 1000);
    sqlite3_finalize(stmt);
    sqlite3_close(db);
    std::cout << "synchronous scan and decode: " << elapsed(start) << " ms\n";
#if __has_include("../src/gui/message_inbox.hpp")
    using neroshop::MessageInbox;
    auto page = std::make_shared<MessageInbox>("alice");
    const auto gui = std::this_thread::get_id();
    int names = 0;
    start = Clock::now();
    auto work = std::async(std::launch::async, [&, weak = std::weak_ptr<MessageInbox>(page)] {
        MessageInbox::load(weak, file, "alice", read, decode, verify, [&](auto& database, const auto& sender) {
            assert(std::this_thread::get_id() != gui);
            ++names;
            return database.displayName(sender);
        });
    });
    auto returned = duration_cast<microseconds>(Clock::now() - start).count();
    int seen = 0, first = -1, batches = 0;
    for (;;) {
        auto batch = page->take();
        assert(batch.rows.size() <= 32 && !batch.failed);
        if (!batch.rows.empty()) {
            if (first == -1) first = elapsed(start);
            ++batches;
        }
        for (const auto& row : batch.rows) {
            assert(row.content == expected.at(seen));
            assert(row.verified == (seen != 0));
            assert(row.name == (seen % 20 < 18 ? "Name " + std::to_string(seen % 20) : row.sender));
            ++seen;
        }
        if (batch.done) break;
        std::this_thread::sleep_for(milliseconds(16));
    }
    work.get();
    int total = elapsed(start);
    assert(seen == 1000 && names == 20 && batches > 1 && first < total);
    std::cout << "worker launch: " << returned << " us, first poll with rows: " << first
              << " ms, drained: " << total << " ms, batches: " << batches << ", names: " << names << '\n';
    // Close a page while the reader is waiting. No GUI call waits for the reader.
    std::promise<void> entered, interrupted;
    auto resume = interrupted.get_future();
    page = std::make_shared<MessageInbox>("alice");
    page->interrupt = [&] { interrupted.set_value(); };
    auto stalled = std::async(std::launch::async, [&, weak = std::weak_ptr<MessageInbox>(page)] {
        MessageInbox::load(weak, file, "alice", [&](const auto& key) {
            entered.set_value();
            assert(resume.wait_for(seconds(2)) == std::future_status::ready);
            return read(key);
        }, decode, verify);
    });
    entered.get_future().wait();
    page.reset();
    stalled.get();
    page = std::make_shared<MessageInbox>("alice");
    std::weak_ptr<MessageInbox> old(page);
    int reads = 0;
    MessageInbox::load(old, file, "alice", [&](const auto& key) {
        ++reads;
        page = std::make_shared<MessageInbox>("bob");
        return read(key);
    }, decode, verify);
    assert(old.expired() && reads == 1 && page->take().rows.empty());
    MessageInbox::load(page, file, "bob", [](const auto&) { return "broken"; }, decode, verify);
    assert(page->take().done);
    page = std::make_shared<MessageInbox>("bob");
    MessageInbox::load(page, file, "bob", [&](const auto&) { return read("0"); }, decode, verify);
    auto foreign = page->take();
    assert(foreign.done && foreign.rows.empty());
    page = std::make_shared<MessageInbox>("alice");
    MessageInbox::load(page, "absent.sqlite3", "alice", read, decode, verify);
    auto absent = page->take();
    assert(absent.failed && absent.done && !std::filesystem::exists("absent.sqlite3"));
    std::cout << "PASS closing during a stalled read, replacement during read, malformed record, wrong recipient and missing file\n";
#else
    std::cerr << "FAIL no background inbox\n";
    return 1;
#endif
}
