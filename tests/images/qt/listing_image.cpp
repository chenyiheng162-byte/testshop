// Exercise the real Qt Quick provider and delegate. Replace just the daemon connection.
#include "core/crypto/sha3.hpp"
#include "core/market/image_record.hpp"
#include "gui/image_loader.hpp"
#include "gui/image_provider.hpp"
#include "gui/value_loader.hpp"
#include <nlohmann/json.hpp>

#include <QBuffer>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QImage>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QTemporaryDir>
#include <QThread>
#include <QVariant>

#include <atomic>
#include <memory>
#include <utility>

#define CHECK(expr) do { if (!(expr)) qFatal("%s:%d: %s", __FILE__, __LINE__, #expr); } while (0)

namespace {
QByteArray encode(const QSize& size, const char* format, QImage::Format depth = QImage::Format_RGB32)
{
    QImage image(size, depth);
    image.fill(Qt::green);
    QBuffer buffer;
    CHECK(buffer.open(QIODevice::WriteOnly));
    CHECK(image.save(&buffer, format));
    return buffer.data();
}

template<class Predicate> void waitFor(Predicate finished, int timeoutMs = 3000)
{
    QElapsedTimer deadline;
    deadline.start();
    while (!finished() && deadline.elapsed() < timeoutMs) {
        QCoreApplication::processEvents();
        QThread::msleep(1);
    }
    CHECK(finished());
}

const QString key(64, 'a');
const QString name = QString(64, 'b') + ".png"; // Current listings hash the basename.
class Provider : public ImageProvider {
public:
    using ImageProvider::ImageProvider;
    QQuickImageResponse* requestImageResponse(const QString& id, const QSize& size) override {
        auto* response = ImageProvider::requestImageResponse(id, size);
        ++submitted;
        return response;
    }
    std::atomic<int> submitted{0};
};
std::atomic<int> requests{0}, cancelledCards{0};
std::atomic<bool> hold{false}, offlineOnce{false}, offline{false};
std::mutex replyMutex;
std::string expectedKey, reply;

QVariantMap listing(const QByteArray& bytes, const QByteArray& response, const QString& filename = name)
{
    CHECK(bytes.size() < 1048576);
    const auto digest = neroshop::crypto::sha3_256(bytes.toStdString());
    const nlohmann::json image = {{"name", filename.toStdString()}, {"id", 0}, {"size", bytes.size()},
                                  {"piece_size", 1048576}, {"pieces", {digest}}};
    const auto rows = ImageLoader::productImages(nlohmann::json::array({image}));
    CHECK(rows.size() == 1);
    const QString manifest = QString::number(bytes.size()) + ":1048576:" + QString::fromStdString(digest);
    CHECK(rows.first().toMap().value("manifest").toString() == manifest);
    std::lock_guard<std::mutex> guard(replyMutex);
    expectedKey = ("image:" + key + ":" + manifest).toStdString();
    reply = response.toBase64().toStdString();
    return {{"key", key}, {"product_images", rows}};
}
}

// A controllable background callback, including a delayed reply while Qt processes events.
namespace neroshop {
ValueLoader::ValueLoader(Callback cb, uint16_t p, int, size_t limit, int timeoutMs, int background)
    : callback(std::move(cb)), port(p), maxValues(limit), timeout(timeoutMs), backgroundLimit(background) {}

ValueLoader::~ValueLoader()
{
    for (auto& worker : threads) worker.join();
}

std::string ValueLoader::load(const std::string& id, bool, Callback onReply)
{
    std::scoped_lock lock(mutex, replyMutex);
    CHECK(id == expectedKey);
    if (pending.try_emplace(id).second) {
        ++requests;
        threads.emplace_back([this, id, data = reply, onReply] {
            for (int i = 0; hold && i < 3000; ++i) QThread::msleep(1);
            CHECK(!hold);
            {
                std::lock_guard<std::mutex> guard(mutex);
                pending.erase(id);
            }
            if (offline || offlineOnce.exchange(false)) onReply(id, {}, Result::NoReply);
            else onReply(id, data, data.empty() ? Result::NotFound : Result::Found);
        });
    }
    return {};
}

void ValueLoader::promote(const std::string&) {}
void ValueLoader::cancel(const std::string&, bool background)
{
    if (background && hold) ++cancelledCards;
}
}

int main(int argc, char** argv)
{
    QTemporaryDir store;
    CHECK(store.isValid());
    qputenv("XDG_CONFIG_HOME", store.path().toUtf8());
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    QQmlEngine engine;
    auto* provider = new Provider("listing", store.path());
    engine.addImageProvider("listing", provider);
    QQmlComponent component(&engine, QUrl("qrc:/ListingImage.qml"));
    CHECK(component.isReady());
    auto open = [&](const QVariantMap& model) {
        std::unique_ptr<QObject> image(component.create());
        CHECK(image && image->setProperty("listing", model));
        return image;
    };
    auto expect = [](const std::unique_ptr<QObject>& image, const QSize& size) {
        // Status values from QtQuick.Image, Error=3 and Ready=1.
        waitFor([&] { return image->property("status").toInt() == (size.isEmpty() ? 3 : 1); });
        if (!size.isEmpty()) CHECK(image->property("sourceSize").toSize() == size);
    };

    const auto png = encode({64, 48}, "PNG");
    const auto jpg = encode({16, 12}, "JPEG");
    expect(open(listing(png, {})), {}); // offline
    auto changed = png;
    changed[0] = '\0'; // The advertised hash differs, but the reply itself is a valid PNG.
    expect(open(listing(changed, png)), {});
    expect(open(listing(png, QByteArray(2097153, 'x'))), {});
    auto damaged = png;
    damaged[29] = char(damaged.at(29) ^ 1); // Bad IHDR CRC, matching manifest and plausible header.
    for (const auto& bad : {encode({12, 12}, "BMP"), encode({1921, 1}, "PNG"), png.left(16), damaged})
        expect(open(listing(bad, bad)), {});

    const auto cached = listing(png, png);
    expect(open(cached), {64, 48});

    // Legacy metadata with no digest must stay local, including the cover thumbnail.
    const QString dir = store.path() + "/listings/" + key;
    CHECK(QDir().mkpath(dir));
    const auto thumbnail = encode({8, 6}, "JPEG");
    QFile file(dir + "/thumbnail.jpg");
    CHECK(file.open(QIODevice::WriteOnly) && file.write(thumbnail) == thumbnail.size());
    file.close();
    // A real Flickable keeps this card alive when it scrolls out of sight.
    QQmlComponent cards(&engine);
    cards.setData(R"(
        import QtQuick 2.12
        Flickable {
            id: viewportItem
            width: 220; height: 220; contentHeight: 900
            Item {
                id: tileItem
                width: 200; height: 200
                CardImage {
                    objectName: "photo"
                    anchors.fill: parent
                    tile: tileItem
                    viewport: viewportItem
                }
            }
        }
    )", QUrl("qrc:/TestCards.qml"));
    CHECK(cards.isReady());
    std::unique_ptr<QObject> flick(cards.create());
    CHECK(flick);
    auto* card = flick->findChild<QObject*>("photo");
    CHECK(card);
    // Even with a local thumbnail.jpg and a cached original, an invalid
    // preview must never fall back to either image or ask for the original.
    auto invalid = cached;
    invalid.insert("thumbnail_image", ImageLoader::productThumbnail(nullptr));
    CHECK(card->setProperty("listing", invalid));
    waitFor([&] { return card->property("settled").toBool(); });
    CHECK(card->property("source").toUrl().isEmpty());
    const int beforeCards = requests;
    const auto cover = encode({50, 50}, "PNG");
    CHECK(card->setProperty("listing", listing(cover, {})));
    auto status = [&] { return card->property("status").toInt(); };
    waitFor([&] { return status() == 1; }); // thumbnail.jpg only
    CHECK(requests == beforeCards);
    CHECK(file.remove());
    CHECK(card->setProperty("automatic", false));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards);
    QFile original(dir + "/" + name);
    CHECK(original.open(QIODevice::WriteOnly) && original.write(cover) == cover.size());
    original.close();
    CHECK(card->setProperty("automatic", true));
    waitFor([&] { return status() == 1; });
    CHECK(requests == beforeCards);
    CHECK(original.remove());
    // A failed preview never borrows a cached original or retries on re-entry.
    const auto small = neroshop::images::describe_thumbnail(thumbnail.toStdString());
    CHECK(small);
    auto entry = neroshop::images::record(*small);
    auto model = cached;
    const auto row = ImageLoader::productThumbnail(entry);
    CHECK(!row.isEmpty());
    model.insert("thumbnail_image", row);
    entry["name"] = "../thumbnail.jpg";
    CHECK(ImageLoader::productThumbnail(entry).isEmpty());
    {
        std::lock_guard<std::mutex> lock(replyMutex);
        expectedKey = ("image:" + key + ":" + row.value("manifest").toString()).toStdString();
        reply.clear();
    }
    CHECK(card->setProperty("listing", model));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards + 1);
    CHECK(flick->setProperty("contentY", 500));
    waitFor([&] { return status() == 0; });
    CHECK(flick->setProperty("contentY", 0));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards + 1);
    QFile saved(dir + "/" + row.value("name").toString());
    auto corruptPreview = thumbnail;
    corruptPreview[10] = char(corruptPreview.at(10) ^ 1);
    CHECK(saved.open(QIODevice::WriteOnly) && saved.write(corruptPreview) == corruptPreview.size());
    saved.close();
    CHECK(card->setProperty("automatic", false));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards + 1);
    CHECK(saved.open(QIODevice::WriteOnly) && saved.write(thumbnail) == thumbnail.size());
    saved.close();
    CHECK(card->setProperty("automatic", true));
    waitFor([&] { return status() == 1; });
    CHECK(requests == beforeCards + 1);

    // A late IPC connection recovers without scrolling. Switching to local
    // mode must reuse that preview and the earlier gallery PNG from memory.
    const auto retryBytes = encode({13, 11}, "JPEG");
    const auto retryThumb = neroshop::images::describe_thumbnail(retryBytes.toStdString());
    CHECK(retryThumb);
    const auto retryRow = ImageLoader::productThumbnail(neroshop::images::record(*retryThumb));
    model.insert("thumbnail_image", retryRow);
    {
        std::lock_guard<std::mutex> lock(replyMutex);
        expectedKey = ("image:" + key + ":" + retryRow.value("manifest").toString()).toStdString();
        reply = retryBytes.toBase64().toStdString();
    }
    offlineOnce = true;
    CHECK(card->setProperty("listing", model));
    waitFor([&] { return status() == 1 && requests == beforeCards + 3; });
    CHECK(card->setProperty("automatic", false));
    waitFor([&] { return status() == 1; });
    CHECK(card->setProperty("listing", cached));
    waitFor([&] { return status() == 1; });
    CHECK(requests == beforeCards + 3);

    // A missing legacy cover cools down only on cards. The page can fetch immediately.
    CHECK(card->setProperty("listing", listing(cover, {})));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards + 3);
    CHECK(card->setProperty("automatic", true));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards + 4);
    CHECK(flick->setProperty("contentY", 500));
    waitFor([&] { return status() == 0; });
    CHECK(flick->setProperty("contentY", 0));
    waitFor([&] { return status() == 3; });
    CHECK(requests == beforeCards + 4);
    expect(open(listing(cover, cover)), {50, 50});
    CHECK(requests == beforeCards + 5);

    // Prolonged IPC failure stops after two retries, without marking the file missing.
    const auto late = encode({52, 52}, "PNG");
    offline = true;
    CHECK(card->setProperty("listing", listing(late, late)));
    waitFor([&] { return status() == 3; }, 9000);
    CHECK(requests == beforeCards + 8);
    offline = false;
    CHECK(flick->setProperty("contentY", 500));
    waitFor([&] { return status() == 0; });
    CHECK(flick->setProperty("contentY", 0));
    waitFor([&] { return status() == 1; });
    CHECK(requests == beforeCards + 9);

    hold = true;
    CHECK(card->setProperty("listing", listing(encode({51, 51}, "PNG"), {})));
    waitFor([&] { return requests == beforeCards + 10; });
    CHECK(flick->setProperty("contentY", 500));
    waitFor([&] { return status() == 0 && cancelledCards == 1; });
    hold = false;
    flick.reset();
    CHECK(file.open(QIODevice::WriteOnly) && file.write(thumbnail) == thumbnail.size());
    file.close();

    // Legacy card URLs must not start a network request.
    ImageLoader local(store.path(), false);
    ImageLoader::Remote missing;
    const auto query = "?id=" + key + "&image_id=";
    CHECK(local.load("listing", query + "thumbnail.jpg", &missing).size() == QSize(8, 6));
    CHECK(local.load("listing", query + name, &missing).isNull());
    CHECK(local.load("listing", query + "../thumbnail.jpg", &missing).isNull());
    CHECK(missing.key.empty());
    const QVariantList rows{QVariantMap{{"name", name}, {"id", 0}}};

    // Four views waiting for one reply must leave local and cached photos usable.
    const int before = requests, submitted = provider->submitted;
    hold = true;
    const auto slow = listing(jpg, jpg, QString(64, 'c') + ".jpg");
    auto first = open(slow), second = open(slow), third = open(slow), fourth = open(slow);
    waitFor([&] { return requests > before && provider->submitted >= submitted + 4; });
    expect(open({{"key", key}, {"product_images", rows}}), {8, 6});
    expect(open(cached), {64, 48});
    CHECK(first->property("status").toInt() == 2); // Loading
    hold = false;
    expect(first, {16, 12});
    expect(second, {16, 12});
    expect(third, {16, 12});
    expect(fourth, {16, 12});
    CHECK(requests == before + 1);

    const auto large = encode({1600, 1600}, "PNG", QImage::Format_RGBA64);
    expect(open(listing(large, large)), {1600, 1600});
    const int downloads = requests;

    // Old avatars use local Qt plugins. A BMP must never be accepted as a listing photo.
    const auto avatarDir = store.path() + "/users/" + key;
    const auto bmpName = QString(64, 'd') + ".bmp";
    CHECK(QDir().mkpath(avatarDir));
    const auto writeImage = [&](const QString& folder, const QByteArray& data) {
        QFile output(folder + "/" + bmpName);
        CHECK(output.open(QIODevice::WriteOnly) && output.write(data) == data.size());
    };
    ImageLoader avatars(store.path(), false);
    const auto avatar = [&] { return avatars.load("avatar", key + "/" + bmpName); };
    const auto bmp = encode({32, 24}, "BMP");
    writeImage(avatarDir, bmp);
    CHECK(avatar().size() == QSize(32, 24));
    CHECK(avatars.load("avatar", query + bmpName).size() == QSize(32, 24));
    writeImage(dir, bmp);
    CHECK(avatars.load("listing", key + "/" + bmpName).isNull());
    writeImage(avatarDir, encode({1921, 1}, "BMP"));
    CHECK(avatar().isNull());
    writeImage(avatarDir, bmp + QByteArray(2097153, 'x'));
    CHECK(avatar().isNull());
    CHECK(requests == downloads);
}
