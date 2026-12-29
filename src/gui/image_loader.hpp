#pragma once

#include "value_loader.hpp"
#include "../core/market/image_validation.hpp"

#include <QCache>
#include <QElapsedTimer>
#include <QImage>
#include <QObject>
#include <QVariantList>
#include <nlohmann/json_fwd.hpp>
#include <atomic>
#include <map>

class ImageLoader : public QObject {
public:
    ImageLoader(const QString& datastore, bool listing);
    static QVariantList productImages(const nlohmann::json& images);
    static QVariantMap productThumbnail(const nlohmann::json& record);
    struct Remote {
        std::string key;
        neroshop::images::Manifest manifest;
        QString thumbnail;
        bool card = false;
    };
    QImage load(const QString& provider, const QString& id, Remote* missing = nullptr);
    QImage thumbnail(const QString& path) const;

    using Resume = std::function<void(QImage)>;
    void fetch(const Remote& remote, const std::atomic<bool>& cancelled, Resume resume);
    void cancel(const std::atomic<bool>& cancelled);
    void stop();

private:
    struct Request {
        std::uint64_t generation;
        bool background;
        bool waiting = false;
        int retries = 0;
        std::map<const std::atomic<bool>*, Resume> viewers;
    };
    void start(const Remote& remote, Request& request);
    void received(const Remote& remote, std::uint64_t generation, const QImage& image,
                  neroshop::ValueLoader::Result result);

    const QString mDatastore;
    std::mutex mMutex;
    std::atomic<bool> mStopping{false};
    std::uint64_t mGeneration = 0;
    std::map<std::string, Request> mPending;
    QCache<QString, QElapsedTimer> mFailedCards{256};
    QCache<QString, QImage> mCache{24 * 1024 * 1024};
    std::unique_ptr<neroshop::ValueLoader> mLoader; // Stop callbacks before destroying their state.
};
