#include "image_provider.hpp"

#include "image_loader.hpp"

ImageProvider::ImageProvider(const QString &name)
    : QQuickImageProvider(QQuickImageProvider::ImageType::Image), mName{name}
{
    mCache.setMaxCost(1024 * 1024 * 10);
}

QImage ImageProvider::requestImage(const QString &id, QSize *size, const QSize &requestedSize)
{
    QImage result;

    {
        std::lock_guard<std::mutex> lock(mCacheMutex);
        if (const auto *cached = mCache.object(id)) result = *cached;
    }

    if (result.isNull()) {
        result = ImageLoader::instance()->load(QString("%1/%2").arg(mName, id));
        if (!result.isNull()) {
            const auto cost = result.sizeInBytes();
            std::lock_guard<std::mutex> lock(mCacheMutex);
            if (cost > 0 && cost <= mCache.maxCost()) {
                mCache.insert(id, new QImage(result), static_cast<int>(cost));
            }
        }
    }

    if (!result.isNull() && !requestedSize.isEmpty()) {
        result = result.scaled(requestedSize, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    }

    if (size) {
        *size = result.size();
    }

    return result;
}

int ImageProvider::cacheSize() const
{
    std::lock_guard<std::mutex> lock(mCacheMutex);
    return mCache.maxCost();
}

void ImageProvider::setCacheSize(int cacheSize)
{
    std::lock_guard<std::mutex> lock(mCacheMutex);
    mCache.setMaxCost(cacheSize);
}

const QString &ImageProvider::name() const
{
    return mName;
}
