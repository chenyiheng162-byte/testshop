// Run on a Qt 5.15 host. No router, image service or user datastore is used.
#include "../src/gui/image_loader.hpp"
#include "../src/gui/image_provider.hpp"
#include "../src/gui/image_service.hpp"

#include <QBuffer>
#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QGuiApplication>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QTemporaryDir>
#include <QThread>
#include <QUrl>
#include <QVariant>

#include <atomic>
#include <memory>

using namespace neroshop::images;

namespace {
#define CHECK(expr) do { if (!(expr)) qFatal("%s:%d: %s", __FILE__, __LINE__, #expr); } while (0)
std::optional<RemoteImage> record;
Bytes reply;
std::atomic<int> lookups{0}, downloads{0};
std::atomic<bool> guiDownload{false};

Bytes encode(const QSize& size, const char* format, QImage::Format depth = QImage::Format_RGB32)
{
    QImage image(size, depth);
    image.fill(Qt::green);
    QBuffer buffer;
    CHECK(buffer.open(QIODevice::WriteOnly));
    CHECK(image.save(&buffer, format));
    const auto& data = buffer.data();
    return Bytes(data.begin(), data.end());
}

void writeFile(const QString& path, const Bytes& bytes)
{
    QFile file(path);
    CHECK(file.open(QIODevice::WriteOnly));
    CHECK(file.write(reinterpret_cast<const char*>(bytes.data()), bytes.size()) == qint64(bytes.size()));
}
}

// Stub only the service boundary. Validation and Qt decoding use production code.
namespace neroshop::images {
std::optional<RemoteImage> lookup(const std::string&, const std::string&)
{
    ++lookups;
    return record;
}

Bytes download(const RemoteImage&)
{
    ++downloads;
    if (QThread::currentThread() == QCoreApplication::instance()->thread()) guiDownload = true;
    return reply;
}
}

int main(int argc, char** argv)
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    QTemporaryDir store;
    CHECK(store.isValid());
    const QString key(64, 'a'), name = QString(64, 'b') + ".png";
    const QString id = key + "/" + name;
    const QString other = QString(64, 'c') + "/" + name;
    const QString dir = store.path() + "/listings/" + key;
    CHECK(QDir().mkpath(dir));
    ImageLoader loader(store.path());
    const auto png = encode({64, 48}, "PNG");
    const auto jpg = encode({16, 12}, "JPEG");
    const auto bmp = encode({16, 12}, "BMP");

    CHECK(ImageLoader::decodeNetworkImage(jpg).size() == QSize(16, 12));
    CHECK(ImageLoader::decodeNetworkImage(bmp).isNull());
    auto oversized = png;
    oversized.resize(2097153);
    CHECK(ImageLoader::decodeNetworkImage(oversized).isNull());
    CHECK(ImageLoader::decodeNetworkImage(encode({1921, 1}, "PNG")).isNull());
    CHECK(ImageLoader::decodeNetworkImage(encode({1601, 1281}, "PNG")).isNull());
    CHECK(ImageLoader::decodeNetworkImage(encode({1280, 1920}, "PNG")).size() == QSize(1280, 1920));

    // No peer or filesystem access from malformed identifiers.
    CHECK(loader.load("listing", "../" + name).isNull());
    CHECK(loader.load("listing", key + "/../../" + name).isNull());
    CHECK(loader.load("listing", key + "/%2e%2e%2f" + name).isNull());
    CHECK(loader.load("avatar", id + "/cover").isNull());
    CHECK(loader.load("listing", id + "?other=1").isNull());
    CHECK(loader.load("other", id).isNull());
    CHECK(lookups == 0);

    // Old records stay local. Only the cover may use the listing thumbnail.
    writeFile(dir + "/thumbnail.jpg", jpg);
    CHECK(loader.load("listing", id + "/cover").size() == QSize(16, 12));
    CHECK(loader.load("listing", id).isNull());
#ifdef Q_OS_UNIX
    CHECK(QFile::link(dir + "/thumbnail.jpg", dir + "/" + name));
    CHECK(loader.load("listing", id).isNull());
    CHECK(QFile::remove(dir + "/" + name));
#endif
    writeFile(dir + "/" + name, png);
    CHECK(loader.load("listing", id).size() == QSize(64, 48));
    CHECK(loader.load("avatar", id).isNull());
    CHECK(downloads == 0);

    record = RemoteImage{"unused", describe(png)};
    CHECK(loader.load("listing", id).size() == QSize(64, 48));
    CHECK(downloads == 0); // verified local copy wins
    CHECK(QFile::remove(dir + "/" + name));
    CHECK(loader.load("listing", other).size() == QSize(64, 48)); // same digest
    CHECK(downloads == 0);

    // Neither invalid transfers nor thumbnail fallbacks poison a subsequent retry.
    const auto large = encode({1600, 1600}, "PNG", QImage::Format_RGBA64);
    record = RemoteImage{"unused", describe(large)};
    reply = png;
    CHECK(loader.load("listing", id + "/cover").size() == QSize(16, 12));
    CHECK(loader.load("listing", id).isNull());
    CHECK(downloads == 2);
    reply = large;
    CHECK(loader.load("listing", id).size() == QSize(1600, 1600));
    CHECK(loader.load("listing", id).size() == QSize(1600, 1600));
    CHECK(downloads == 3);
    // A digest match alone does not make another Qt image format safe to display.
    record = RemoteImage{"unused", describe(bmp)};
    reply = bmp;
    CHECK(loader.load("avatar", id).isNull());
    CHECK(downloads == 4);

    // Exercise the real image:// URL and make a fresh request through QML.
    record = RemoteImage{"unused", describe(png)};
    reply = png;
    guiDownload = false;
    QQmlEngine engine;
    engine.addImageProvider("avatar", new ImageProvider("avatar", store.path()));
    QQmlComponent component(&engine);
    component.setData("import QtQuick 2.12\nImage { source: 'image://avatar/" + id.toUtf8() + "' }", QUrl());
    std::unique_ptr<QObject> image(component.create());
    CHECK(image);
    QElapsedTimer deadline;
    deadline.start();
    while (image->property("status").toInt() != 1 && deadline.elapsed() < 5000) {
        app.processEvents();
        QThread::msleep(1);
    }
    CHECK(image->property("status").toInt() == 1); // Image.Ready
    CHECK(image->property("sourceSize").toSize() == QSize(64, 48));
    CHECK(!guiDownload && downloads == 5);
}
