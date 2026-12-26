// Standalone Qt adapter test. No wallet, daemon or SAM session.
#include "../src/gui/image_model.hpp"
#include "../src/core/protocol/p2p/image_metadata.hpp"
#include "../src/core/protocol/p2p/image_protocol.hpp"

#include <QDir>
#include <QGuiApplication>
#include <QImage>
#include <QTemporaryDir>

using namespace neroshop::images;

#define CHECK(expr) do { if (!(expr)) qFatal("%s:%d: %s", __FILE__, __LINE__, #expr); } while (false)

int main(int argc, char** argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    QTemporaryDir root;
    CHECK(root.isValid());
    QDir dir(root.path());
    CHECK(dir.mkpath("a") && dir.mkpath("b"));
    const auto first = dir.filePath("a/photo.png");
    const auto second = dir.filePath("b/photo.png");
    QImage sample(128, 128, QImage::Format_RGB32);
    sample.fill(Qt::blue);
    CHECK(sample.save(first));
    sample.fill(Qt::red);
    CHECK(sample.save(second));

    const auto a = submitted(imageObject(first, 0), false);
    const auto b = submitted(imageObject(second, 1), false);
    CHECK(!a.data.empty() && a.name != b.name);
    CHECK(a.stream_host.empty() && b.stream_host.empty());
    CHECK(a.name == describe(a.data).digest + ".png");
    CHECK(b.name == describe(b.data).digest + ".png");
    const QString key(64, 'c');
    CHECK(saveLocal(first, key, root.path()));
    CHECK(saveLocal(second, key, root.path()));
    CHECK(!saveLocal(first, "../a", root.path()));
    CHECK(QImage(dir.filePath(key + "/" + QString::fromStdString(b.name))) == sample);

    auto record = image_metadata(a);
    record["id"] = 0;
    auto other = image_metadata(b);
    other["id"] = 1;
    const auto list = productImages(key, nlohmann::json::array({record, other, nullptr, {{"id", "1"}}}));
    CHECK(list.size() == 2);
    CHECK(list.at(1).toMap().value("name").toString().toStdString() == b.name);
    CHECK(avatarImage(key.toStdString(), record).value("name").toString().toStdString() == a.name);
    CHECK(avatarImage(key.toStdString(), {{"name", 4}}).isEmpty());

    QImage oversized(1921, 1, QImage::Format_RGB32);
    oversized.fill(Qt::blue);
    CHECK(oversized.save(first));
    CHECK(!imageObject(first, 0).contains("data"));
    CHECK(!saveLocal(first, key, root.path()));
}
