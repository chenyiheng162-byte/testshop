#pragma once
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTemporaryDir>
#include <QVariantMap>
#include <sqlite3.h>

#include "qt_loader.hpp"
#include "neroshop_config.hpp"

// Use the production path resolver with a private XDG configuration directory.
// Never create or edit a real profile, even when run outside the shell script.
class TestMappings {
public:
    explicit TestMappings(const char *rows) {
        if (!root.isValid()) qFatal("cannot create temporary directory");
        qputenv("XDG_CONFIG_HOME", root.path().toUtf8());
        QDir data(QString::fromStdString(neroshop::get_default_database_path()));
        if (!data.absolutePath().startsWith(root.path() + "/") || !data.mkpath("."))
            qFatal("unsafe test database path");
        sqlite3 *db = nullptr;
        const auto path = data.filePath(NEROSHOP_DATABASE_FILENAME).toUtf8();
        if (sqlite3_open(path.constData(), &db) != SQLITE_OK ||
            sqlite3_exec(db, "CREATE TABLE mappings(search_term TEXT,key TEXT,content TEXT)",
                         nullptr, nullptr, nullptr) != SQLITE_OK ||
            sqlite3_exec(db, rows, nullptr, nullptr, nullptr) != SQLITE_OK)
            qFatal("cannot create fixture database");
        sqlite3_close(db);
    }
private:
    QTemporaryDir root;
};

namespace neroshop {
// Fixtures use the already flattened listing fields. No currency provider.
struct ListingsModel {
    enum { ModelDataRole = Qt::UserRole + 1 };
    static QVariantMap parse(const QString &key, const QByteArray &value) {
        auto listing = QJsonDocument::fromJson(value).object().toVariantMap();
        if (!listing.isEmpty()) listing.insert("key", key);
        return listing;
    }
};
}
