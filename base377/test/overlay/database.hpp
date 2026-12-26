#pragma once
#include <sqlite3.h>
#include <string>
#include <vector>
namespace neroshop {
namespace db { struct Sqlite3 { sqlite3* h = nullptr; sqlite3* get_handle() const { return h; }
    int execute_params(const std::string&, const std::vector<std::string>&) { return 0; } int get_integer_params(const std::string&, const std::vector<std::string>&) { return 0; } }; }
inline db::Sqlite3* get_database() { static db::Sqlite3 d; return &d; }
}
