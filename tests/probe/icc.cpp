// Fork only: what Qt does with a colour profile when a turned photo is saved again.
#include "gui/product_photo.hpp"
#include <QColorSpace>
#include <QCoreApplication>
#include <cstdio>
int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    QImage wide(64, 32, QImage::Format_RGB32);
    wide.fill(QColor(200, 40, 40));
    QBuffer out; out.open(QIODevice::WriteOnly); wide.save(&out, "JPEG");
    const QByteArray icc = QColorSpace(QColorSpace::DisplayP3).iccProfile();
    QByteArray app2("ICC_PROFILE\0\1\1", 14); app2 += icc;
    const int n = app2.size() + 2;
    app2.prepend(char(n & 0xff)).prepend(char(n >> 8)).prepend(char(0xe2)).prepend(char(0xff));
    QByteArray jpeg = out.data();
    jpeg.insert(2, app2);
    jpeg.insert(2, QByteArray::fromHex("ffe100224578696600004d4d002a000000080001011200030000000100060000" "00000000"));
    neroshop::photos::write("turned.jpg", jpeg);
    const auto p = neroshop::photos::prepare("turned.jpg", 0);
    const QByteArray kept = p["original"].toByteArray();
    std::printf("qt %s: width %d, profile segments %d, identical %d\n", qVersion(), p["width"].toInt(),
                int(kept.count("ICC_PROFILE")), int(kept.contains(app2)));
}
