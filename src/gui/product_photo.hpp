#pragma once
#include "../core/market/image_validation.hpp"

#include <QBuffer>
#include <QDir>
#include <QFileInfo>
#include <QImageReader>
#include <QPainter>
#include <QSaveFile>
#include <QVariantMap>

namespace neroshop::photos {

// Run in a worker. Preview, piece hashes and publication use the same snapshot.
inline QVariantMap prepare(const QString& path, int id) {
    QFile file(path);
    constexpr int limit = NEROSHOP_MAX_IMAGE_SIZE;
    if (!QFileInfo(path).isFile() || !file.open(QIODevice::ReadOnly) || file.size() > limit) return {};
    auto bytes = file.read(limit + 1);
    if (bytes.isEmpty() || bytes.size() > limit || file.error() != QFile::NoError) return {};
    auto data = images::without_metadata(bytes.toStdString());
    const auto format = images::inspect(data);
    if (format == images::Format::Invalid) return {};
    const bool png = format == images::Format::Png;
    // A phone often saves a photo sideways, with a tag that says how to turn it. The tag is gone
    // with the rest of the metadata, so turn the pixels themselves. The size was checked above.
    if (!png) {
        QBuffer tagged(&bytes);
        if (!tagged.open(QIODevice::ReadOnly)) return {};
        QImageReader turn(&tagged, "jpeg");
        turn.setAutoDetectImageFormat(false);
        if (turn.transformation() != QImageIOHandler::TransformationNone) {
            turn.setAutoTransform(true);
            const QImage turned = turn.read();
            QBuffer saved;
            if (turned.isNull() || !saved.open(QIODevice::WriteOnly) || !turned.save(&saved, "JPEG", 92)) return {};
            data = images::without_metadata(saved.data().toStdString());
            if (data.size() > limit || images::inspect(data) != format) return {};
        }
    }
    bytes = QByteArray::fromStdString(data);
    QBuffer input(&bytes);
    if (!input.open(QIODevice::ReadOnly)) return {};
    QImageReader reader(&input, png ? "png" : "jpeg");
    reader.setAutoDetectImageFormat(false);
    const auto size = reader.size();
    if (!images::valid_dimensions(size.width(), size.height())) return {};
    const QImage image = reader.read();
    if (image.isNull() || image.size() != size) return {};

    const QSize box(192, 192);
    QImage thumbnail(size.boundedTo(box) == size ? size :
                     size.scaled(box, Qt::KeepAspectRatio).expandedTo(QSize(1, 1)), QImage::Format_RGB32);
    thumbnail.fill(Qt::white);
    QPainter painter(&thumbnail);
    painter.setRenderHint(QPainter::SmoothPixmapTransform);
    painter.drawImage(thumbnail.rect(), image);
    painter.end();
    QBuffer preview;
    if (!preview.open(QIODevice::WriteOnly) || !thumbnail.save(&preview, "JPEG")) return {};

    constexpr int piece = 512 * 1024;
    QStringList hashes;
    for (int offset = 0; offset < bytes.size(); offset += piece) {
        const auto hash = crypto::sha3_256(data.substr(offset, piece));
        if (!images::valid_digest(hash)) return {};
        hashes << QString::fromStdString(hash);
    }
    const auto digest = crypto::sha3_256(data);
    if (!images::valid_digest(digest)) return {};
    return {{"name", QString::fromStdString(digest) + (png ? ".png" : ".jpg")},
            {"size", bytes.size()}, {"id", id}, {"width", size.width()}, {"height", size.height()},
            {"piece_size", piece}, {"pieces", hashes}, {"original", bytes},
            {"preview", QString::fromLatin1(preview.data().toBase64())}};
}

inline bool write(const QString& path, const QByteArray& bytes) {
    QSaveFile file(path);
    return !bytes.isEmpty() && file.open(QIODevice::WriteOnly)
        && file.write(bytes) == bytes.size() && file.commit();
}

inline bool store(const QString& root, const QString& key, const QList<QVariantMap>& photos) {
    if (photos.empty() || !images::valid_digest(key.toStdString())) return false;
    QDir dir(QDir(root).filePath(key));
    if (QFileInfo(dir.path()).isSymLink() || !dir.mkpath(".")) return false;
    for (const auto& photo : photos) {
        const auto bytes = photo["original"].toByteArray();
        const auto data = bytes.toStdString();
        const auto format = images::inspect(data);
        if (format == images::Format::Invalid) return false;
        const auto digest = crypto::sha3_256(data);
        const QString name = QString::fromStdString(digest) + (format == images::Format::Png ? ".png" : ".jpg");
        if (!images::valid_digest(digest) || name != photo["name"].toString()
            || !write(dir.filePath(name), bytes)) return false;
    }
    return write(dir.filePath("thumbnail.jpg"), QByteArray::fromBase64(photos.front()["preview"].toByteArray()));
}

}
