#pragma once

#include "image_loader.hpp"
#include <QQuickImageProvider>
#include <QThreadPool>
#include <atomic>

class ImageProvider : public QQuickAsyncImageProvider {
public:
    explicit ImageProvider(const QString& name, const QString& datastore = {});
    ~ImageProvider() override;
    QQuickImageResponse* requestImageResponse(const QString& id, const QSize& requestedSize) override;

private:
    const QString mName;
    ImageLoader mLoader;
    std::atomic<bool> mStopping{false};
    QThreadPool mPool;
};
