// Qt 5.15, QtCore + QtGui. No wallet, display or daemon required.
#include "gui/product_photo.hpp"
#include <QCoreApplication>
#include <QTemporaryDir>
#include <cassert>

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
    assert(QImage(base + "thumbnail.jpg").width() == 192);
    QImage large(1601, 1601, QImage::Format_RGB32);
    large.fill(Qt::red);
    assert(large.save(path));
    assert(neroshop::photos::prepare(path, 0).isEmpty());
    assert(original.save(path, "BMP"));
    assert(neroshop::photos::prepare(path, 0).isEmpty());
    assert(original.save(path, "JPEG"));
    assert(!neroshop::photos::prepare(path, 0).isEmpty());
    assert(QFile::resize(path, 2097153));
    assert(neroshop::photos::prepare(path, 0).isEmpty());
}
