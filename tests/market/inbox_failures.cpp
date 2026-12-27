// c++ -std=c++17 -Isrc -isystem external/json/single_include tests/market/inbox_failures.cpp -lsqlite3 -o inbox_failures
#include "gui/inbox.hpp"
#include <cassert>
#include <stdexcept>

namespace inbox = neroshop::inbox;

int main() {
    sqlite3* db = nullptr;
    assert(sqlite3_open(":memory:", &db) == SQLITE_OK);
    const std::string sender(95, 'a');
    // A missing table must not stop a subsequent reload.
    assert(inbox::keys(db, "buyer").empty());
    assert(inbox::displayName(db, sender).empty());
    assert(sqlite3_exec(db, R"SQL(
        CREATE TABLE mappings(search_term TEXT, key TEXT, content TEXT);
        INSERT INTO mappings VALUES
            ('buyer','one','message'),
            ('buyer','one','message'),
            ('someone else','two','message'),
            ('buyer','three','listing'),
            ('seller','profile','user'),
            ('not seller','profile','message'),
            ('other','another','user');
    )SQL", nullptr, nullptr, nullptr) == SQLITE_OK);
    const auto address = "INSERT INTO mappings VALUES('" + sender + "','profile','user')";
    assert(sqlite3_exec(db, address.c_str(), nullptr, nullptr, nullptr) == SQLITE_OK);
    assert((inbox::keys(db, "buyer") == std::vector<std::string>{"one"}));
    assert(inbox::keys(db, "missing").empty());
    assert(inbox::displayName(db, sender) == "seller");
    assert(inbox::displayName(db, "missing").empty());

    int decryptions = 0;
    auto decrypt = [&](const std::string& text, const std::string& from) {
        ++decryptions;
        if (text == "unreadable") return std::pair<std::string, std::string>{};
        if (text == "unavailable") throw std::runtime_error("decryption failed");
        assert(text == "encoded" && from == "encoded-sender");
        return std::make_pair(std::string("hello"), sender);
    };
    auto verify = [&](const std::string& text, const std::string& from, const std::string& sig) {
        assert(text == "hello" && from == sender);
        if (sig == "unavailable") throw std::runtime_error("wallet unavailable");
        return sig == "good";
    };
    auto read = [&](const std::string& raw) { return inbox::read(raw, "buyer", decrypt, verify); };
    const nlohmann::json valid = {
        {"metadata","message"}, {"recipient_id","buyer"}, {"sender_id","encoded-sender"},
        {"signature","good"}, {"content","encoded"}, {"timestamp","2026-01-01T00:00:00Z"}
    };
    for (const auto* bad : {"", "{", "{}", "[]"}) assert(!read(bad));
    auto wrong = valid;
    wrong["recipient_id"] = "someone else";
    assert(!read(wrong.dump()));
    wrong = valid;
    wrong["metadata"] = "listing";
    assert(!read(wrong.dump()));
    assert(decryptions == 0);

    for (const auto* name : {"sender_id", "content", "timestamp", "signature"}) {
        auto malformed = valid;
        malformed[name] = nullptr;
        assert(!read(malformed.dump()));
    }
    auto unreadable = valid;
    unreadable["content"] = "unreadable";
    assert(!read(unreadable.dump()));
    for (const auto* name : {"content", "signature"}) {
        auto unavailable = valid;
        unavailable[name] = "unavailable";
        assert(!read(unavailable.dump()));
    }
    // Retry succeeds, and a bad signature remains distinguishable from a wallet error.
    auto retry = read(valid.dump());
    assert(retry && retry->verified && retry->content == "hello" && retry->sender == sender);
    auto invalidSignature = valid;
    invalidSignature["signature"] = "bad";
    auto unverified = read(invalidSignature.dump());
    assert(unverified && !unverified->verified);
    assert((inbox::keys(db, "buyer") == std::vector<std::string>{"one"}));
    assert(sqlite3_close(db) == SQLITE_OK);

    // Later batches reuse the wallet, and a failed creation is retried.
    inbox::Verifier<int> verifier;
    int creations = 0;
    auto none = [&] { ++creations; return std::unique_ptr<int>(); };
    auto make = [&] { ++creations; return std::make_unique<int>(7); };
    auto seven = [](int value) { return value == 7; };
    bool refused = false;
    try { verifier.check(none, seven); } catch (const std::runtime_error&) { refused = true; }
    assert(refused && creations == 1);
    assert(verifier.check(make, seven) && verifier.check(make, seven));
    assert(creations == 2);
}
