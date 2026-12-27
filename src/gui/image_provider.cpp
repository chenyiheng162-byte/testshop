#include "image_provider.hpp"

#include <QRunnable>
#include <exception>

namespace {
class ImageResponse final : public QQuickImageResponse, public QRunnable {
public:
    ImageResponse(ImageLoader& loader, const std::atomic<bool>& stopping,
                  const QString& provider, const QString& id, const QSize& size)
        : loader(loader), stopping(stopping), provider(provider), id(id), size(size)
    {
        setAutoDelete(false); // Qt Quick owns the response until finished().
    }

    void cancel() override { cancelled = true; }

    void run() override
    {
        if (!cancelled && !stopping) {
            try {
                image = loader.load(provider, id, stopping, cancelled);
                if (!image.isNull() && !size.isEmpty() &&
                    (size.width() < image.width() || size.height() < image.height()))
                    image = image.scaled(size, Qt::KeepAspectRatio, Qt::SmoothTransformation);
            } catch (const std::exception&) {
                // An unavailable peer must not abort the Qt worker thread.
                image = {};
            }
        }
        emit finished();
    }

    QQuickTextureFactory* textureFactory() const override
    {
        return image.isNull() ? nullptr : QQuickTextureFactory::textureFactoryForImage(image);
    }

    QString errorString() const override
    {
        return image.isNull() ? QStringLiteral("Image unavailable") : QString();
    }

private:
    ImageLoader& loader;
    const std::atomic<bool>& stopping;
    const QString provider, id;
    const QSize size;
    QImage image;
    std::atomic<bool> cancelled{false};
};
}

ImageProvider::ImageProvider(const QString& name, const QString& datastore)
    : mName(name), mLoader(datastore, name == "listing")
{
    // Bound outstanding transfers without blocking Qt Quick's shared image thread.
    mPool.setMaxThreadCount(2);
}

ImageProvider::~ImageProvider()
{
    mStopping = true;
    mPool.waitForDone();
}

QQuickImageResponse* ImageProvider::requestImageResponse(const QString& id, const QSize& requestedSize)
{
    auto* response = new ImageResponse(mLoader, mStopping, mName, id, requestedSize);
    mPool.start(response);
    return response;
}
