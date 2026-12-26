#include "image_loader.hpp"
#include "image_service.hpp"
#include "../neroshop_config.hpp"

#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QRegularExpression>

using namespace neroshop::images;

namespace {
QByteArray localBytes(const QString& root, const QString& relative)
{
    const QString base = QDir(root).canonicalPath();
    if (base.isEmpty()) return {};
    const QString path = base + "/" + relative;
    const QFileInfo info(path);
    if (!info.isFile() || info.canonicalFilePath() != path ||
        info.size() <= 0 || info.size() > qint64(NEROSHOP_MAX_IMAGE_SIZE)) return {};

    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) return {};
    QByteArray data = file.read(NEROSHOP_MAX_IMAGE_SIZE + 1);
    if (file.error() != QFile::NoError || data.size() != info.size()) return {};
    return data;
}

QImage decode(QByteArray data, bool network)
{
    if (data.isEmpty() || data.size() > int(NEROSHOP_MAX_IMAGE_SIZE)) return {};
    QBuffer buffer(&data);
    if (!buffer.open(QIODevice::ReadOnly)) return {};

    QImageReader reader(&buffer);
    if (network) {
        // Never let a network response select a different Qt decoder via a suffix.
        if (data.startsWith("\x89PNG\r\n\x1a\n")) reader.setFormat("png");
        else if (data.startsWith("\xff\xd8\xff")) reader.setFormat("jpeg");
        else return {};
        reader.setAutoDetectImageFormat(false);
    }
    const QSize header = reader.size();
    if (!valid_dimensions(header.width(), header.height())) return {};
    QImage image = reader.read();
    if (image.size() != header || !valid_dimensions(image.width(), image.height())) return {};
    return image;
}
}

ImageLoader::ImageLoader(const QString& datastore)
    : mDatastore(datastore.isEmpty() ? QString::fromStdString(neroshop::get_default_database_path())
                                     : datastore)
{
}

QImage ImageLoader::decodeNetworkImage(const Bytes& bytes)
{
    if (bytes.empty() || bytes.size() > NEROSHOP_MAX_IMAGE_SIZE) return {};
    return decode(QByteArray::fromRawData(reinterpret_cast<const char*>(bytes.data()),
                                         int(bytes.size())), true);
}

QImage ImageLoader::load(const QString& provider, const QString& id)
{
    const bool listing = provider == "listing";
    if (!listing && provider != "avatar") return {};
    // The GUI writes hashed basenames. No peer-supplied directory or query string.
    static const QRegularExpression path(
        R"(\A([0-9a-f]{64})/([0-9a-f]{64}\.(?i:bmp|gif|jpe?g|png|tiff?|svg))(/cover)?\z)");
    const auto match = path.match(id);
    if (!match.hasMatch()) return {};
    const bool cover = !match.captured(3).isEmpty();
    if (cover && !listing) return {};
    const QString key = match.captured(1);
    const QString name = match.captured(2);
    const QString dir = QString::fromLatin1(listing ? NEROSHOP_CATALOG_FOLDER_NAME
                                                    : NEROSHOP_AVATAR_FOLDER_NAME) + "/" + key + "/";
    const auto remote = lookup(key.toStdString(), name.toStdString());
    if (!remote) {
        // Legacy records lack a whole-file digest. They stay local.
        auto image = decode(localBytes(mDatastore, dir + name), false);
        if (!image.isNull()) return image;
    } else if (valid(remote->manifest)) {
        const auto& manifest = remote->manifest;
        const auto digest = QString::fromStdString(manifest.digest);
        {
            QMutexLocker lock(&mMutex);
            auto* hit = mCache.object(digest);
            if (hit && hit->manifest.size == manifest.size && hit->manifest.pieces == manifest.pieces)
                return hit->image;
        }
        const auto local = localBytes(mDatastore, dir + name);
        Bytes bytes(local.begin(), local.end());
        const bool localMatch = verify(manifest, bytes);
        if (!localMatch) bytes = download(*remote);
        if (localMatch || verify(manifest, bytes)) {
            auto image = decodeNetworkImage(bytes);
            if (!image.isNull()) {
                QMutexLocker lock(&mMutex);
                // QCache can reject an oversized entry. Keep the local image alive.
                if (image.sizeInBytes() <= mCache.maxCost())
                    mCache.insert(digest, new Entry{manifest, image}, int(image.sizeInBytes()));
                return image;
            }
        }
    }
    if (cover) return decode(localBytes(mDatastore, dir + "thumbnail.jpg"), false);
    return {};
}
