"""Exercise the backend with counting stand-ins for Qt image I/O and hashing."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "src/gui/backend.cpp").read_text()
limits = source[source.index("bool neroshop::Backend::isSupportedImageDimension"):source.index("double neroshop::Backend::weightToKg")]
upload = source[source.index("QVariantMap neroshop::Backend::uploadImageToObject"):source.index("int neroshop::Backend::getProductStarCount")]
program = r'''
#include <vector>
#include "market/image.hpp"
#include <cassert>
#include <cstdint>
#include <map>
#include <vector>
#include <string>
using QString = std::string;
using qint64 = int64_t;
constexpr qint64 NEROSHOP_MAX_IMAGE_SIZE = 2 * 1024 * 1024;
struct QVariant {
    std::string text;
    qint64 number = 0;
    QVariant() = default;
    QVariant(qint64 n) : number(n) {}
    QVariant(const std::string& s) : text(s) {}
    template<class T> static QVariant fromValue(T n) { return QVariant(n); }
    qint64 toLongLong() const { return number; }
};
struct QVariantMap : std::map<QString,QVariant> {
    using map::map;
    bool contains(QString key) const { return count(key); }
    QVariant value(QString key) const { return at(key); }
};
struct QStringList : QVariant { void append(QString) {} };
struct QByteArray : QVariant { void append(const char*, int) {} };
struct QSize {
    int w, h;
    int width() const { return w; }
    int height() const { return h; }
    bool isValid() const { return w >= 0 && h >= 0; }
};
qint64 bytes;
QSize pixels;
int decodes, probes, hashes;
struct QFileInfo {
    QFileInfo(QString) {}
    qint64 size() const { return bytes; }
    bool isFile() const { return true; }
};
struct QImage {
    QImage(QString) { ++decodes; }
    QSize size() const { return pixels; }
};
struct QImageReader {
    QImageReader(QString) { ++probes; }
    QSize size() const { return pixels; }
    bool canRead() const { return true; }
};
namespace neroshop {
namespace crypto { std::string sha3_256(const std::string& s) { return "hash-" + s; } }
struct FilePiece { std::string hash; size_t bytes; std::vector<unsigned char> data; };
struct FilePieceHasher {
    FilePieceHasher(size_t) {}
    std::vector<FilePiece> hash_file(std::string) { ++hashes; return {{"piece",size_t(bytes),{}}}; }
};
struct Backend {
    QString tr(const char* text) { return text; }
    bool isSupportedImageDimension(int,int);
    bool isSupportedImageSizeBytes(SIZE_TYPE);
    QVariantMap imageFileInfo(const QString&);
    QVariantMap uploadImageToObject(const QString&, int);
};
}
''' + limits + upload + r'''
int main() {
    neroshop::Backend backend;
    int failures = 0;
    auto check = [&](bool ok, const char* label) {
        if(!ok) { ++failures; std::cerr << "FAIL " << label << '\n'; }
    };
    for(qint64 n : {qint64(0), NEROSHOP_MAX_IMAGE_SIZE + 1, qint64((1LL << 33) + 1)}) {
        bytes = n;
        pixels = {32,32};
        auto info = backend.uploadImageToObject("a.png",0);
        check(!info.count("name") && !hashes && !decodes && !probes, "size before opening");
    }
    bytes = NEROSHOP_MAX_IMAGE_SIZE;
    decodes = hashes = 0;
    for(QSize dimensions : {QSize{-1,-1}, QSize{0,2}, QSize{1920,1281}, QSize{1601,1601}}) {
        pixels = dimensions;
        auto info = backend.uploadImageToObject("a.png",0);
        check(!info.count("name") && !hashes && !decodes, "dimensions before hashing");
    }
    pixels = {1280,1920};
    hashes = decodes = 0;
    auto name = [&](QString path) { return backend.uploadImageToObject(path,0)["name"].text; };
    check(name("/photos.1/image") == "hash-image", "dotted parent");
    check(name("C:\\photos\\image") == "hash-image", "no suffix");
    check(name("/photos.1/a.b.JPG") == "hash-a.b.JPG", "old cache name");
    check(hashes == 3 && !decodes, "accepted images only need a header");
    return failures != 0;
}
'''
# QString is std::string here. Strip the identity conversions.
program = program.replace("SIZE_TYPE", "qint64" if "SizeBytes(qint64" in limits else "int")
program = program.replace("QString::fromStdString(", "(").replace(".toStdString()", "")
with tempfile.TemporaryDirectory() as temp:
    binary = Path(temp) / "pick"
    subprocess.run([os.environ.get("CXX","c++"), "-std=c++17", "-Isrc/core", "-x", "c++", "-", "-o", str(binary)],
                   cwd=root, input=program, text=True, check=True)
    raise SystemExit(subprocess.run([str(binary)], cwd=temp).returncode)
