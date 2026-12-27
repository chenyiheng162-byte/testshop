#include "image_loader.hpp"
#include "../core/market/image_timeouts.hpp"

#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QRegularExpression>
#include <QStringList>
#include <nlohmann/json.hpp>
#include <limits>

using namespace neroshop::images;
using neroshop::ValueLoader;

namespace {
bool validName(const QString& name, bool avatar = false)
{
    static const QRegularExpression pattern(R"(\A[0-9a-f]{64}\.(?i:jpe?g|png)\z)");
    static const QRegularExpression legacy(R"(\A[0-9a-f]{64}\.(?i:bmp|gif|tiff?|svg)\z)");
    return pattern.match(name).hasMatch() || (avatar && legacy.match(name).hasMatch());
}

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
    const auto bytes = file.read(NEROSHOP_MAX_IMAGE_SIZE + 1);
    if (file.error() != QFile::NoError || bytes.size() != info.size()) return {};
    return bytes;
}

QImage decode(QByteArray data, const Manifest* expected = nullptr, bool localAvatar = false)
{
    if (data.isEmpty() || data.size() > int(NEROSHOP_MAX_IMAGE_SIZE)) return {};
    QBuffer buffer(&data);
    if (!buffer.open(QIODevice::ReadOnly)) return {};
    QImageReader reader(&buffer);
    // Only avatars from the local account store retain the other formats in MainPage's picker.
    if (!localAvatar) {
        const std::string_view bytes(data.constData(), size_t(data.size()));
        if (expected && !verify(*expected, bytes)) return {};
        const auto format = inspect(bytes);
        if (format == Format::Invalid) return {};
        reader.setFormat(format == Format::Png ? "png" : "jpeg");
        reader.setAutoDetectImageFormat(false);
    }
    const QSize dimensions = reader.size();
    if (!valid_dimensions(dimensions.width(), dimensions.height())) return {};
    auto image = reader.read();
    return image.size() == dimensions ? image : QImage{};
}
}

QVariantList ImageLoader::productImages(const nlohmann::json& images)
{
    QVariantList result;
    if (!images.is_array()) return result;
    for (const auto& record : images) {
        if (result.size() == 6) break; // The product gallery has six slots.
        if (!record.contains("id") || !record["id"].is_number_integer() || record["id"] < 0 ||
            record["id"] > std::numeric_limits<int>::max() || !record.contains("name") ||
            !record["name"].is_string() || record["name"].get_ref<const std::string&>().size() > 69) continue;
        const auto name = QString::fromStdString(record["name"].get<std::string>());
        if (!validName(name)) continue;
        QVariantMap item{{"name", name}, {"id", record["id"].get<int>()}};
        if (record.contains("size") || record.contains("piece_size") || record.contains("pieces")) {
            if (!record.contains("size") || !record["size"].is_number_integer() ||
                record["size"] <= 0 || record["size"] > NEROSHOP_MAX_IMAGE_SIZE ||
                !record.contains("piece_size") || !record["piece_size"].is_number_integer() ||
                record["piece_size"] <= 0 || record["piece_size"] > NEROSHOP_MAX_IMAGE_SIZE ||
                !record.contains("pieces") || !record["pieces"].is_array() || record["pieces"].size() > 128) continue;
            Manifest manifest{record["size"].get<size_t>(), record["piece_size"].get<size_t>(), {}};
            for (const auto& piece : record["pieces"]) {
                if (!piece.is_string() || !valid_digest(piece.get_ref<const std::string&>())) break;
                manifest.pieces.push_back(piece.get<std::string>());
            }
            const auto encoded = encode(manifest);
            if (encoded.empty() || manifest.pieces.size() != record["pieces"].size()) continue;
            item.insert("manifest", QString::fromStdString(encoded));
        }
        result.append(item);
    }
    return result;
}

ImageLoader::ImageLoader(const QString& datastore, bool listing)
    : mDatastore(datastore.isEmpty() ? QString::fromStdString(neroshop::get_default_database_path())
                                     : datastore)
{
    // Reserve one local worker. Never put image bodies in the listing cache.
    if (listing) mLoader = std::make_unique<ValueLoader>(
        [this](const auto& key, const auto& value, auto result) { received(key, value, result); },
        NEROSHOP_IPC_DEFAULT_PORT, network_workers + 1, 0,
        std::chrono::duration_cast<std::chrono::milliseconds>(ipc_timeout).count());
}

QImage ImageLoader::load(const QString& provider, const QString& id,
                         const std::atomic<bool>& stopping, const std::atomic<bool>& cancelled)
{
    const bool listing = provider == "listing";
    if (!listing && provider != "avatar") return {};
    auto parts = id.split('/');
    const bool cover = listing && parts.last() == "cover";
    if (cover) parts.removeLast();
    if (parts.size() != 2 && !(listing && parts.size() == 3)) return {};
    const auto key = parts[0].toStdString();
    if (!valid_digest(key) || !validName(parts[1], !listing)) return {};
    Manifest manifest;
    const bool remote = parts.size() == 3;
    if (remote && !parse(parts[2].toStdString(), manifest)) return {};

    const auto dir = QString::fromLatin1(listing ? NEROSHOP_CATALOG_FOLDER_NAME
                                                : NEROSHOP_AVATAR_FOLDER_NAME) + "/" + parts[0] + "/";
    auto image = decode(localBytes(mDatastore, dir + parts[1]), remote ? &manifest : nullptr, !listing);
    if (image.isNull() && remote && mLoader && !stopping && !cancelled)
        image = fetch("image:" + key + ":" + encode(manifest), manifest, stopping, cancelled);
    if (image.isNull() && cover) return decode(localBytes(mDatastore, dir + "thumbnail.jpg"));
    return image;
}

// Only the provider workers wait here. A cancelled delegate releases its interest even
// while the daemon is disconnected, when ValueLoader normally keeps retrying indefinitely.
QImage ImageLoader::fetch(const std::string& key, const Manifest& manifest,
                          const std::atomic<bool>& stopping, const std::atomic<bool>& cancelled)
{
    using namespace std::chrono;
    std::unique_lock lock(mMutex);
    if (auto* hit = mCache.object(QString::fromStdString(key))) return *hit;
    auto& request = mPending[key];
    if (++request.users == 1) {
        request.manifest = manifest;
        mLoader->load(key);
    }
    const auto deadline = steady_clock::now() + viewer_timeout;
    while (!request.done && !stopping && !cancelled && steady_clock::now() < deadline)
        mReady.wait_for(lock, milliseconds(50));

    auto image = request.image;
    if (--request.users == 0) {
        mLoader->cancel(key);
        mPending.erase(key);
    }
    return image;
}

void ImageLoader::received(const std::string& key, const std::string& value, ValueLoader::Result result)
{
    std::unique_lock lock(mMutex);
    auto it = mPending.find(key);
    if (it == mPending.end()) return;
    const auto manifest = it->second.manifest;
    lock.unlock();

    QImage image;
    if (result == ValueLoader::Result::Found && value.size() == (manifest.size + 2) / 3 * 4) {
        const auto encoded = QByteArray::fromRawData(value.data(), int(value.size()));
        image = decode(QByteArray::fromBase64(encoded, QByteArray::AbortOnBase64DecodingErrors), &manifest);
    }

    lock.lock();
    it = mPending.find(key);
    if (it == mPending.end()) return;
    if (!image.isNull() && image.sizeInBytes() <= mCache.maxCost())
        mCache.insert(QString::fromStdString(key), new QImage(image), int(image.sizeInBytes()));
    it->second.image = image;
    it->second.done = true;
    mReady.notify_all();
}
