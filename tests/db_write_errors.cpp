// Compile this file alone with -std=c++17 -I. -DFMT_HEADER_ONLY -Iexternal/fmt/include
// -Iexternal/json/include -lsqlite3. Run in a fresh temporary directory.
#include "src/core/database/sqlite3/sqlite3.hpp"
#include <cassert>
#include <filesystem>
#include <thread>

static int releases;
static bool inject;
static int finish(sqlite3_stmt* statement) {
    if (!inject) return sqlite3_finalize(statement);
    if (++releases == 1) assert(sqlite3_finalize(statement) == SQLITE_OK);
    return SQLITE_IOERR; // Count a second attempt without touching a freed statement.
}
#define sqlite3_finalize finish
#include "src/core/database/sqlite3/sqlite3.cpp"
#undef sqlite3_finalize

int main() {
    neroshop::Logger::instance().set_log_to_file(false);
    using neroshop::db::Sqlite3;
    const char* file = "write-test.sqlite3";
    if (std::filesystem::exists(file)) return 2;
    sqlite3* handle = nullptr;
    assert(sqlite3_open(file, &handle) == SQLITE_OK);
    assert(sqlite3_exec(handle, "PRAGMA journal_mode=DELETE; CREATE TABLE old(value TEXT UNIQUE);"
                       "INSERT INTO old VALUES('keep');", nullptr, nullptr, nullptr) == SQLITE_OK);
    assert(sqlite3_close(handle) == SQLITE_OK);
    int failures = 0;
    Sqlite3 missing;
    assert(!missing.open("absent.db", SQLITE_OPEN_READONLY));
    assert(missing.get_error().first == SQLITE_CANTOPEN && !missing.get_handle());
    using neroshop::db::WriteStatus;
    static int notified = 0;
    WriteStatus::notify = [](int code) { notified = code; };
    {
        Sqlite3 ro(file, SQLITE_OPEN_READONLY);
        std::cout << "read-only open: " << ro.get_error().first << '\n';
        failures += ro.get_error().first != SQLITE_OK;
        assert(ro.get_text("PRAGMA journal_mode") == "delete");
        assert(ro.get_text("SELECT value FROM old") == "keep");
        assert(ro.execute_params("INSERT INTO old VALUES(?)", {"bad"}) == SQLITE_READONLY);
    }
    {
        Sqlite3 db(file);
        assert(db.get_text("PRAGMA journal_mode") == "wal");
        int pages = db.get_integer("PRAGMA page_count");
        assert(pages > 0);
        assert(db.get_integer("PRAGMA max_page_count=" + std::to_string(pages)) == pages);
        WriteStatus request;
        std::thread other([] { WriteStatus::failed(SQLITE_ERROR); });
        other.join();
        assert(request.code == SQLITE_OK);
        int rc = db.execute_params("INSERT INTO old VALUES(?)", {std::string(1024*1024, 'x')});
        std::cout << "limited to " << pages << " pages: " << rc << '\n';
        assert(rc == SQLITE_FULL && db.get_error().first == SQLITE_FULL);
        assert(request.code == SQLITE_FULL && notified == SQLITE_FULL);
        assert(db.execute("INSERT INTO old VALUES(zeroblob(1048576))") == SQLITE_FULL);
        assert(db.get_integer("SELECT count(*) FROM old") == 1);
        assert(db.execute_params("INSERT INTO old VALUES(?)", {"keep"}) == SQLITE_CONSTRAINT);
        assert(db.execute_params("INSERT INTO absent VALUES(?)", {"bad"}) == SQLITE_ERROR);
        int length = sqlite3_limit(db.get_handle(), SQLITE_LIMIT_LENGTH, 1024);
        assert(db.execute_params("INSERT INTO old VALUES(?)", {std::string(2048, 'x')}) == SQLITE_TOOBIG);
        sqlite3_limit(db.get_handle(), SQLITE_LIMIT_LENGTH, length);
        inject = true;
        rc = db.execute_params("UPDATE old SET value=? WHERE 0", {"ignored"});
        inject = false;
        std::cout << "injected finalize: " << rc << ", calls: " << releases << '\n';
        failures += releases != 1 || rc != SQLITE_IOERR || db.get_error().first != SQLITE_IOERR;
        assert(sqlite3_next_stmt(db.get_handle(), nullptr) == nullptr);
        assert(db.execute("PRAGMA max_page_count=4096") == SQLITE_OK);
        assert(db.execute_params("INSERT INTO old VALUES(?)", {"new"}) == SQLITE_OK);
        assert(request.code == SQLITE_FULL);
    }
    WriteStatus next;
    assert(next.code == SQLITE_OK);
    Sqlite3 reopened(file, SQLITE_OPEN_READONLY);
    assert(reopened.get_integer("SELECT count(*) FROM old WHERE value IN ('keep','new')") == 2);
    assert(reopened.get_text("PRAGMA integrity_check") == "ok");
    return failures != 0;
}
