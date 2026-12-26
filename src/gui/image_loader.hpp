#pragma once

#include "../core/protocol/p2p/image_protocol.hpp"
#include <QCache>
#include <QImage>
#include <QMutex>
#include <QString>

// One loader per provider. Only verified original images enter the memory cache.
class ImageLoader {
public:
    explicit ImageLoader(const QString& datastore = {});
    QImage load(const QString& provider, const QString& id);
    static QImage decodeNetworkImage(const neroshop::images::Bytes& bytes);

private:
    struct Entry {
        neroshop::images::Manifest manifest;
        QImage image;
    };
    const QString mDatastore;
    QMutex mMutex;
    QCache<QString, Entry> mCache{24 * 1024 * 1024};
};
