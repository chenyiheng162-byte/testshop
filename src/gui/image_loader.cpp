#include "image_loader.hpp"
#include "../core/market/image_record.hpp"
#include "../core/market/image_timeouts.hpp"

#include <QBuffer>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QRegularExpression>
#include <QStringList>
#include <QUrlQuery>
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

QByteArray localBytes(const QString& root, const QString& relative, qint64 limit = NEROSHOP_MAX_IMAGE_SIZE)
{
    const QString base = QDir(root).canonicalPath();
    if (base.isEmpty()) return {};
    const QString path = base + "/" + relative;
    const QFileInfo info(path);
    if (!info.isFile() || info.canonicalFilePath() != path ||
        info.size() <= 0 || info.size() > limit) return {};
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) return {};
    const auto bytes = file.read(limit + 1);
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
        if (result.size() == gallery_size) break;
        if (!record.contains("id") || !record["id"].is_number_integer() || record["id"] < 0 ||
            record["id"] > std::numeric_limits<int>::max() || !record.contains("name") ||
            !record["name"].is_string() || record["name"].get_ref<const std::string&>().size() > 69) continue;
        const auto name = QString::fromStdString(record["name"].get<std::string>());
        if (!validName(name)) continue;
        QVariantMap item{{"name", name}, {"id", record["id"].get<int>()}};
        if (record.contains("size") || record.contains("piece_size") || record.contains("pieces")) {
            const auto manifest = read_manifest(record);
            if (!manifest) continue;
            item.insert("manifest", QString::fromStdString(encode(*manifest)));
        }
        result.append(item);
    }
    return result;
}

QVariantMap ImageLoader::productThumbnail(const nlohmann::json& record)
{
    const auto manifest = read_manifest(record, true);
    if (!manifest) return {};
    return {{"name", QString::fromStdString(manifest->pieces.front() + ".jpg")},
            {"manifest", QString::fromStdString(encode(*manifest))}};
}

ImageLoader::ImageLoader(const QString& datastore, bool listing)
    : mDatastore(datastore.isEmpty() ? QString::fromStdString(neroshop::get_default_database_path())
                                     : datastore)
{
    // Reserve one local worker and keep one network worker free for product pages.
    if (listing) mLoader = std::make_unique<ValueLoader>(
        ValueLoader::Callback{}, NEROSHOP_IPC_DEFAULT_PORT, network_workers + 1, 0,
        std::chrono::duration_cast<std::chrono::milliseconds>(ipc_timeout).count(), network_workers - 1);
}

QImage ImageLoader::load(const QString& provider, const QString& id, Remote* missing)
{
    if (mStopping) return {};
    const bool listing = provider == "listing";
    if (!listing && provider != "avatar") return {};
    // Inventory and avatar query URLs only address local files.
    if (id.startsWith("?id=") || id.startsWith("id=")) {
        const QUrlQuery query(id.startsWith('?') ? id.mid(1) : id);
        const auto key = query.queryItemValue("id");
        const auto name = query.queryItemValue("image_id");
        if (!valid_digest(key.toStdString()) ||
            (!validName(name, !listing) && !(listing && name == "thumbnail.jpg"))) return {};
        const auto folder = QString::fromLatin1(listing ? NEROSHOP_CATALOG_FOLDER_NAME
                                                       : NEROSHOP_AVATAR_FOLDER_NAME);
        return decode(localBytes(mDatastore, folder + "/" + key + "/" + name), nullptr, !listing);
    }
    auto parts = id.split('/');
    const bool card = listing && (parts.last() == "card" || parts.last() == "local");
    const bool localOnly = card && parts.last() == "local";
    const bool cover = card || (listing && parts.last() == "cover");
    if (cover) parts.removeLast();
    if (parts.size() != 2 && !(listing && parts.size() == 3)) return {};
    const auto key = parts[0].toStdString();
    if (!valid_digest(key) || !validName(parts[1], !listing)) return {};
    Manifest manifest;
    const bool remote = parts.size() == 3;
    if (remote && !parse(parts[2].toStdString(), manifest)) return {};

    if (manifest.thumbnail && (!card || parts[1].toStdString() != manifest.pieces.front() + ".jpg")) return {};
    const auto dir = QString::fromLatin1(listing ? NEROSHOP_CATALOG_FOLDER_NAME
                                                : NEROSHOP_AVATAR_FOLDER_NAME) + "/" + parts[0] + "/";
    const auto limit = manifest.thumbnail ? thumbnail_limit : NEROSHOP_MAX_IMAGE_SIZE;
    auto image = decode(localBytes(mDatastore, dir + parts[1], limit), remote ? &manifest : nullptr, !listing);
    if (!image.isNull()) return image;
    if (card) {
        // Only legacy covers may use a local preview without a signed hash.
        if (!manifest.thumbnail) image = thumbnail(dir + "thumbnail.jpg");
        if (!image.isNull() || localOnly) return image;
    }
    if (remote && mLoader && missing) {
        missing->key = "image:" + key + ":" + encode(manifest);
        missing->manifest = std::move(manifest);
        missing->card = card;
        if (cover && !card) missing->thumbnail = dir + "thumbnail.jpg";
    } else if (cover && !card) return thumbnail(dir + "thumbnail.jpg");
    return image;
}

QImage ImageLoader::thumbnail(const QString& path) const
{
    return mStopping ? QImage{} : decode(localBytes(mDatastore, path));
}

// Resume only queues work on the provider pool. Never signal Qt or wait for a worker under mMutex.
void ImageLoader::fetch(const Remote& remote, const std::atomic<bool>& cancelled, Resume resume)
{
    std::lock_guard lock(mMutex);
    if (mStopping || cancelled) return resume({});
    const auto cacheKey = QString::fromStdString(remote.key);
    if (auto* hit = mCache.object(cacheKey)) return resume(*hit);
    // Scrolling or recycling a delegate must not keep asking for a missing preview.
    constexpr int cooldownMs = 5 * 60 * 1000;
    if (auto* miss = mFailedThumbnails.object(cacheKey); miss && !miss->hasExpired(cooldownMs))
        return resume({});
    auto& request = mPending[remote.key];
    if (request.viewers.empty()) {
        request.generation = ++mGeneration;
        request.background = remote.card;
        mLoader->load(remote.key, request.background, [this, generation = request.generation, manifest = remote.manifest](
                const auto& key, const auto& value, auto result) {
            QImage image;
            if (result == ValueLoader::Result::Found && value.size() == (manifest.size + 2) / 3 * 4) {
                const auto encoded = QByteArray::fromRawData(value.data(), int(value.size()));
                image = decode(QByteArray::fromBase64(encoded, QByteArray::AbortOnBase64DecodingErrors), &manifest);
            }
            received(key, generation, image, manifest.thumbnail);
        });
    } else if (!remote.card && request.background) {
        mLoader->promote(remote.key);
        request.background = false;
    }
    request.viewers.emplace(&cancelled, std::move(resume));
}

void ImageLoader::received(const std::string& key, std::uint64_t generation, const QImage& image, bool thumbnail)
{
    std::lock_guard lock(mMutex);
    auto it = mPending.find(key);
    if (it == mPending.end() || it->second.generation != generation) return; // Cancelled or reopened during decode.
    if (thumbnail && image.isNull()) {
        auto* miss = new QElapsedTimer;
        miss->start();
        mFailedThumbnails.insert(QString::fromStdString(key), miss);
    }
    if (!image.isNull() && image.sizeInBytes() <= mCache.maxCost())
        mCache.insert(QString::fromStdString(key), new QImage(image), int(image.sizeInBytes()));
    mLoader->cancel(key, it->second.background);
    for (auto& viewer : it->second.viewers) viewer.second(image);
    mPending.erase(it);
}

void ImageLoader::cancel(const std::atomic<bool>& cancelled)
{
    std::lock_guard lock(mMutex);
    for (auto it = mPending.begin(); it != mPending.end(); ++it) {
        auto& viewers = it->second.viewers;
        auto viewer = viewers.find(&cancelled);
        if (viewer == viewers.end()) continue;
        viewer->second({});
        viewers.erase(viewer);
        if (viewers.empty()) {
            mLoader->cancel(it->first, it->second.background);
            mPending.erase(it);
        }
        return;
    }
}

void ImageLoader::stop()
{
    std::lock_guard lock(mMutex);
    mStopping = true;
    for (auto& [key, request] : mPending) {
        mLoader->cancel(key, request.background);
        for (auto& viewer : request.viewers) viewer.second({});
    }
    mPending.clear();
}
