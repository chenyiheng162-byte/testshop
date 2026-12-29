// Qt 5.15, QtCore + QtGui. No wallet, display or daemon required.
#include "gui/product_photo.hpp"
#include <QColorSpace>
#include <QCoreApplication>
#include <QTemporaryDir>
#include <cassert>
#include <random>

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QTemporaryDir dir;
    const QString path = dir.filePath("test.png");
    QImage original(1600, 1600, QImage::Format_RGB32);
    original.fill(Qt::green);
    assert(original.save(path));
    const auto photo = neroshop::photos::prepare(path, 0);
    assert(!photo.isEmpty() && photo["width"].toInt() == 1600);
    const QString key(64, 'a');
    assert(!neroshop::photos::store(dir.path(), "../escape", {photo}));
    original.fill(Qt::blue);
    assert(original.save(path));
    const auto second = neroshop::photos::prepare(path, 1);
    assert(photo["name"] != second["name"]);
    assert(neroshop::photos::store(dir.path(), key, {photo,second}));
    const auto base = dir.filePath(key + "/");
    QImage stored(base + photo["name"].toString());
    assert(stored.pixelColor(10,10) == QColor(Qt::green));
    using namespace neroshop;
    const auto preview = photos::preview_bytes(photo);
    const auto thumb = images::describe_thumbnail(preview.toStdString());
    assert(thumb && thumb->size <= 32768);
    QFile hashed(base + QString::fromStdString(thumb->name));
    assert(hashed.open(QIODevice::ReadOnly) && hashed.readAll() == preview);
    hashed.close();
    const QImage local(base + "thumbnail.jpg");
    assert(local.size() == QSize(256, 256) && local.pixelColor(0, 0).green() > 240);
    // A manual stock edit of an old listing uses only its verified first original.
    assert(hashed.remove());
    nlohmann::json first = {{"name", photo["name"].toString().toStdString()}, {"id", 0},
                            {"size", photo["size"].toInt()}, {"piece_size", 512 * 1024},
                            {"pieces", {photo["pieces"].toStringList().first().toStdString()}}};
    assert(photos::prepare_existing(dir.path(), key, first) && hashed.exists());
    first["pieces"] = {std::string(64, '0')};
    assert(!photos::prepare_existing(dir.path(), key, first));
    first["name"] = "../test.png";
    assert(!photos::prepare_existing(dir.path(), key, first));

    auto checkPreview = [&](const QImage& input, QSize expected) {
        assert(input.save(path));
        const auto data = photos::preview_bytes(photos::prepare(path, 0));
        assert(data.size() > 0 && data.size() <= 32768);
        const auto decoded = QImage::fromData(data, "JPEG");
        assert(decoded.size() == expected);
        return decoded;
    };
    for (auto size : {QSize(1, 1), QSize(3, 5), QSize(1, 1920), QSize(1920, 1), QSize(1024, 512)}) {
        QImage clear(size, QImage::Format_ARGB32);
        clear.fill(Qt::transparent);
        const QSize expected = size.width() == 1024 ? QSize(256, 128) : size.boundedTo(QSize(256, 256));
        assert(checkPreview(clear, expected).pixelColor(0, 0) == QColor(Qt::white));
    }
    QImage noise(256, 256, QImage::Format_RGB32);
    std::mt19937 rng(17);
    for (int y = 0; y < noise.height(); ++y)
        for (int x = 0; x < noise.width(); ++x) noise.setPixel(x, y, rng() | 0xff000000u);
    checkPreview(noise, noise.size());
    QImage large(1601, 1601, QImage::Format_RGB32);
    large.fill(Qt::red);
    assert(large.save(path));
    assert(neroshop::photos::prepare(path, 0).isEmpty());
    assert(original.save(path, "BMP"));
    assert(neroshop::photos::prepare(path, 0).isEmpty());
    assert(original.save(path, "JPEG"));
    assert(!neroshop::photos::prepare(path, 0).isEmpty());
    // EXIF orientation 6 (turn a quarter clockwise): the stored pixels are turned, the tag is gone
    QImage wide(64, 32, QImage::Format_RGB32);
    wide.fill(Qt::red);
    assert(wide.save(path, "JPEG"));
    QFile file(path);
    assert(file.open(QIODevice::ReadOnly));
    QByteArray jpeg = file.readAll();
    file.close();
    const auto exif = QByteArray::fromHex("ffe100224578696600004d4d002a00000008"
                                          "0001011200030000000100060000" "00000000");
    jpeg.insert(2, exif);
    assert(neroshop::photos::write(path, jpeg));
    const auto turned = neroshop::photos::prepare(path, 0);
    assert(turned["width"].toInt() == 32 && turned["height"].toInt() == 64);
    assert(!turned["original"].toByteArray().contains("Exif"));
    // turning must not lose the colour profile, or the colours of a wide gamut photo change
    const QByteArray icc = QColorSpace(QColorSpace::DisplayP3).iccProfile();
    QByteArray app2("ICC_PROFILE\0\1\1", 14);
    app2 += icc;
    const int length = app2.size() + 2;
    app2.prepend(char(length & 0xff)).prepend(char(length >> 8)).prepend(char(0xe2)).prepend(char(0xff));
    jpeg.insert(2, app2);
    assert(neroshop::photos::write(path, jpeg));
    const auto wide_gamut = neroshop::photos::prepare(path, 0);
    const QByteArray kept = wide_gamut["original"].toByteArray();
    assert(wide_gamut["width"].toInt() == 32);
    assert(kept.count("ICC_PROFILE") == 1 && kept.contains(app2));
    assert(QFile::resize(path, 2097153));
    assert(neroshop::photos::prepare(path, 0).isEmpty());
}
