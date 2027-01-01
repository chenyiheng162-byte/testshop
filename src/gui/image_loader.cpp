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
#include <QTimer>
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
        const auto format = expected ? verified_format(*expected, bytes) : inspect(bytes);
        if (format == Format::Invalid) return {};
        reader.setFormat(format == Format::Png ? "png" : "jpeg");
        reader.setAutoDetectImageFormat(false);
    }
    const QSize dimensions = reader.size();
    if (!valid_dimensions(dimensions.width(), dimensions.height())) return {};
    if (expected && expected->thumbnail &&
        (dimensions.width() > thumbnail_edge || dimensions.height() > thumbnail_edge)) return {};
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
    const auto remoteKey = remote ? "image:" + key + ":" + encode(manifest) : std::string{};
    if (remote) {
        std::lock_guard lock(mMutex);
        if (auto* hit = mCache.object(QString::fromStdString(remoteKey))) return *hit;
    }
    if (card) {
        // Only legacy covers may use a local preview without a signed hash.
        if (!manifest.thumbnail) image = thumbnail(dir + "thumbnail.jpg");
        if (!image.isNull() || localOnly) return image;
    }
    if (remote && mLoader && missing) {
        missing->key = remoteKey;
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
    if (remote.card) {
        // Product pages always bypass the card cooldown, even for the same legacy cover.
        constexpr int cooldownMs = 30 * 1000;
        auto* miss = mFailedCards.object(cacheKey);
        if (miss && !miss->hasExpired(cooldownMs)) return resume({});
    }
    auto& request = mPending[remote.key];
    if (request.viewers.empty()) {
        request.background = remote.card;
        start(remote, request);
    } else if (!remote.card && request.background) {
        request.background = false;
        if (request.waiting) start(remote, request); // Don't wait for a card timer on the product page.
        else mLoader->promote(remote.key);
    }
    request.viewers.emplace(&cancelled, std::move(resume));
}

// Called with mMutex held. Each attempt owns one ValueLoader subscription.
void ImageLoader::start(const Remote& remote, Request& request)
{
    request.waiting = false;
    request.generation = ++mGeneration;
    mLoader->load(remote.key, request.background, [this, generation = request.generation, remote](
            const auto&, const auto& value, auto result) {
        QImage image;
        if (result == ValueLoader::Result::Found && value.size() == (remote.manifest.size + 2) / 3 * 4) {
            const auto encoded = QByteArray::fromRawData(value.data(), int(value.size()));
            image = decode(QByteArray::fromBase64(encoded, QByteArray::AbortOnBase64DecodingErrors), &remote.manifest);
        }
        received(remote, generation, image, result);
    });
}

void ImageLoader::received(const Remote& remote, std::uint64_t generation, const QImage& image,
                           ValueLoader::Result result)
{
    std::lock_guard lock(mMutex);
    auto it = mPending.find(remote.key);
    if (it == mPending.end() || it->second.generation != generation) return;
    auto& request = it->second;
    mLoader->cancel(remote.key, request.background);
    using Result = ValueLoader::Result;
    if (request.background && request.retries < 2 &&
        (result == Result::NoReply || result == Result::Unavailable)) {
        // Wait past the provider's 10 s backoff on Tor. IPC may be ready much sooner.
        const int delay = result == Result::Unavailable ? 11000 : (request.retries ? 5000 : 1000);
        ++request.retries;
        request.waiting = true;
        // ValueLoader threads have no Qt event loop. Arm the timer on our own thread.
        QMetaObject::invokeMethod(this, [this, remote, generation, delay] {
            QTimer::singleShot(delay, this, [this, remote, generation] {
                std::lock_guard lock(mMutex);
                auto it = mPending.find(remote.key);
                if (it != mPending.end() && it->second.generation == generation)
                    start(remote, it->second);
            });
        }, Qt::QueuedConnection);
        return;
    }
    const auto key = QString::fromStdString(remote.key);
    if (remote.card && (result == Result::NotFound ||
                        (!remote.manifest.thumbnail && result == Result::Found && image.isNull()))) {
        auto* miss = new QElapsedTimer;
        miss->start();
        mFailedCards.insert(key, miss);
    }
    if (!image.isNull() && image.sizeInBytes() <= mCache.maxCost()) {
        mFailedCards.remove(key);
        mCache.insert(key, new QImage(image), int(image.sizeInBytes()));
    }
    for (auto& viewer : request.viewers) viewer.second(image);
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
            if (!it->second.waiting) mLoader->cancel(it->first, it->second.background);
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
        if (!request.waiting) mLoader->cancel(key, request.background);
        for (auto& viewer : request.viewers) viewer.second({});
    }
    mPending.clear();
}
