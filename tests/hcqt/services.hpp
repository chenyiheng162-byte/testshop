#pragma once

#include <QHash>
#include <QVariantMap>
#include <nlohmann/json_fwd.hpp>
#include <sqlite3.h>
#include <iostream>

namespace fixture {
inline QHash<QString, QByteArray> cache;
inline QHash<QString, int> reads;
inline QHash<QString, double> rates;
inline sqlite3 *database = nullptr;
}

namespace neroshop {
namespace db {
struct Sqlite3 {
    sqlite3 *get_handle() const { return fixture::database; }
};
}
inline db::Sqlite3 *get_database() {
    static db::Sqlite3 handle;
    return &handle;
}
template<class... Args>
void log_error(const std::string &message, const Args&... args) {
    std::cerr << message;
    ((std::cerr << ' ' << args), ...);
    std::cerr << '\n';
}
struct ImageLoader {
    static QVariantList productImages(const nlohmann::json &) { return {}; }
};
struct Backend {
    static bool hasNsfwTag(const QVariantMap &) { return false; }
    static bool isIllicitItem(const QVariantMap &) { return false; }
};
}
