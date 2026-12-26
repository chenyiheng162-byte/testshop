#include "gui/inventory_keys.hpp"

#include <algorithm>
#include <cassert>
#include <fstream>
#include <iostream>

int main(int argc, char **argv) {
    assert(argc == 2);
    const std::string path = argv[1];
    using neroshop::readInventoryKeys;
    // Opening a store before the daemon has created the index must not create it.
    assert(!readInventoryKeys(path, "me").error.empty());
    assert(!std::ifstream(path).good());

    sqlite3 *writer = nullptr;
    assert(sqlite3_open(path.c_str(), &writer) == SQLITE_OK);
    assert(!readInventoryKeys(path, "me").error.empty()); // no schema
    const auto execute = [writer](const char *sql) {
        const int rc = sqlite3_exec(writer, sql, nullptr, nullptr, nullptr);
        if(rc != SQLITE_OK) std::cerr << sqlite3_errmsg(writer) << '\n';
        assert(rc == SQLITE_OK);
    };
    execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content);"
            "INSERT INTO mappings VALUES"
            "('me','b','listing'),('me','b','listing'),('me','a','listing'),"
            "('me',NULL,'listing'),('me','c','message'),('me2','d','listing'),"
            "('seller''s','e','listing');");

    auto result = readInventoryKeys(path, "me");
    assert(result.error.empty());
    std::sort(result.keys.begin(), result.keys.end());
    assert((result.keys == std::vector<std::string>{"a", "b"}));
    assert(readInventoryKeys(path, "seller's").keys == std::vector<std::string>{"e"});
    assert(readInventoryKeys(path, "me' OR 1=1 --").keys.empty());
    assert(readInventoryKeys(path, "me2").keys == std::vector<std::string>{"d"});
    // The reader has released its statement and snapshot before the daemon replies.
    execute("BEGIN EXCLUSIVE; DELETE FROM mappings WHERE key = 'a'; COMMIT;");
    assert(readInventoryKeys(path, "me").keys == std::vector<std::string>{"b"});
    assert(sqlite3_close(writer) == SQLITE_OK);
}
