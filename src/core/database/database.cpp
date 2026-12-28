#include "database.hpp"

#include "../../neroshop_config.hpp"

#include <filesystem>

namespace neroshop {

// Resolve the current user's directory only when opening the connection.
static std::string database_file() {
    const auto directory = get_default_database_path();
    #if !defined(NEROSHOP_BUILD_GUI) && !defined(NEROSHOP_BUILD_CLI)
    std::filesystem::create_directories(directory);
    #endif
    return directory + "/" + NEROSHOP_DATABASE_FILENAME;
}

db::Sqlite3 * get_database() {
    // Clients must NEVER write to the main database at any moment!!
    #if defined(NEROSHOP_BUILD_GUI) || defined(NEROSHOP_BUILD_CLI)
    static db::Sqlite3 database_obj { database_file(), SQLITE_OPEN_READONLY };
    #else
    static db::Sqlite3 database_obj { database_file() };
    #endif
    return &database_obj;
}

db::Sqlite3 * get_client_database() {
    std::string database_path = neroshop::get_default_database_path();
    std::string user_database_file = NEROSHOP_USERDATA_FILENAME;
    static db::Sqlite3 user_database_obj { database_path + "/" + user_database_file };
    return &user_database_obj;
}

}
