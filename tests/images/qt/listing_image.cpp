// Exercise the real Qt Quick provider and delegate. Replace just the daemon connection.
#include "core/crypto/sha3.hpp"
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

template<class Predicate> void waitFor(Predicate finished)
{
    QElapsedTimer deadline;
    deadline.start();
    while (!finished() && deadline.elapsed() < 3000) {
        QCoreApplication::processEvents();
        QThread::msleep(1);
    }
    CHECK(finished());
}

const QString key(64, 'a');
const QString name = QString(64, 'b') + ".png"; // Current listings hash the basename.
std::atomic<int> requests{0};
std::atomic<bool> hold{false};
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
ValueLoader::ValueLoader(Callback cb, uint16_t p, int, size_t limit, int timeoutMs)
    : callback(std::move(cb)), port(p), maxValues(limit), timeout(timeoutMs) {}

ValueLoader::~ValueLoader()
{
    for (auto& worker : threads) worker.join();
}

std::string ValueLoader::load(const std::string& id)
{
    std::scoped_lock lock(mutex, replyMutex);
    CHECK(id == expectedKey);
    if (pending.insert(id).second) {
        ++requests;
        threads.emplace_back([this, id, data = reply] {
            for (int i = 0; hold && i < 3000; ++i) QThread::msleep(1);
            CHECK(!hold);
            {
                std::lock_guard<std::mutex> guard(mutex);
                pending.erase(id);
            }
            callback(id, data, data.empty() ? Result::NotFound : Result::Found);
        });
    }
    return {};
}

void ValueLoader::cancel(const std::string&) {}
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
    engine.addImageProvider("listing", new ImageProvider("listing", store.path()));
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

    const int before = requests;
    hold = true;
    auto first = open(listing(png, png));
    auto second = open(listing(png, png));
    waitFor([&] { return requests > before; });
    CHECK(first->property("status").toInt() == 2); // Loading, GUI is still responsive.
    hold = false;
    expect(first, {64, 48});
    expect(second, {64, 48});
    CHECK(requests == before + 1);

    expect(open(listing(jpg, jpg, QString(64, 'c') + ".jpg")), {16, 12});
    const auto large = encode({1600, 1600}, "PNG", QImage::Format_RGBA64);
    expect(open(listing(large, large)), {1600, 1600});

    // Legacy metadata with no digest must stay local, including the cover thumbnail.
    const int downloads = requests;
    const QString dir = store.path() + "/listings/" + key;
    CHECK(QDir().mkpath(dir));
    QFile file(dir + "/thumbnail.jpg");
    CHECK(file.open(QIODevice::WriteOnly) && file.write(jpg) == jpg.size());
    file.close();
    const QVariantList rows{QVariantMap{{"name", name}, {"id", 0}}};
    expect(open({{"key", key}, {"product_images", rows}}), {16, 12});
    CHECK(requests == downloads);

    // Old avatars use local Qt plugins. A BMP must never be accepted as a listing photo.
    const auto avatarDir = store.path() + "/users/" + key;
    const auto bmpName = QString(64, 'd') + ".bmp";
    CHECK(QDir().mkpath(avatarDir));
    const auto writeImage = [&](const QString& folder, const QByteArray& data) {
        QFile output(folder + "/" + bmpName);
        CHECK(output.open(QIODevice::WriteOnly) && output.write(data) == data.size());
    };
    ImageLoader avatars(store.path(), false);
    const std::atomic<bool> active{false};
    const auto avatar = [&] { return avatars.load("avatar", key + "/" + bmpName, active, active); };
    const auto bmp = encode({32, 24}, "BMP");
    writeImage(avatarDir, bmp);
    CHECK(avatar().size() == QSize(32, 24));
    writeImage(dir, bmp);
    CHECK(avatars.load("listing", key + "/" + bmpName, active, active).isNull());
    writeImage(avatarDir, encode({1921, 1}, "BMP"));
    CHECK(avatar().isNull());
    writeImage(avatarDir, bmp + QByteArray(2097153, 'x'));
    CHECK(avatar().isNull());
    CHECK(requests == downloads);
}
