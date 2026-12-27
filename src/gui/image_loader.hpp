#pragma once

#include "value_loader.hpp"
#include "../core/market/image_validation.hpp"

#include <QCache>
#include <QImage>
#include <QVariantList>
#include <nlohmann/json_fwd.hpp>
#include <atomic>
#include <map>

class ImageLoader {
public:
    ImageLoader(const QString& datastore, bool listing);
    static QVariantList productImages(const nlohmann::json& images);
    QImage load(const QString& provider, const QString& id,
                const std::atomic<bool>& stopping, const std::atomic<bool>& cancelled);

private:
    struct Request {
        neroshop::images::Manifest manifest;
        int users = 0;
        bool done = false;
        QImage image;
    };
    QImage fetch(const std::string& key, const neroshop::images::Manifest& manifest,
                 const std::atomic<bool>& stopping, const std::atomic<bool>& cancelled);
    void received(const std::string& key, const std::string& value, neroshop::ValueLoader::Result result);

    const QString mDatastore;
    std::mutex mMutex;
    std::condition_variable mReady;
    std::map<std::string, Request> mPending;
    QCache<QString, QImage> mCache{24 * 1024 * 1024};
    std::unique_ptr<neroshop::ValueLoader> mLoader; // Stop callbacks before destroying their state.
};
