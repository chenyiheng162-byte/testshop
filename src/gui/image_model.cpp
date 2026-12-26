#include "image_model.hpp"

#include "image_loader.hpp"
#include "image_service.hpp"
#include "../neroshop_config.hpp"

#include <nlohmann/json.hpp>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QRegularExpression>
#include <QSaveFile>

#include <limits>

namespace neroshop::images {

QVariantMap imageObject(const QString& path, int id) {
    QFile file(path);
    if (id < 0 || !QFileInfo(path).isFile() || !file.open(QIODevice::ReadOnly)) return {};
    const auto size = file.size();
    const auto dimensions = QImageReader(&file).size();
    QVariantMap image{{"width", dimensions.width()}, {"height", dimensions.height()}, {"size", size}};
    // Keep these properties so QML can explain why it rejected a draft.
    if (size <= 0 || size > qint64(NEROSHOP_MAX_IMAGE_SIZE) ||
        !valid_dimensions(dimensions.width(), dimensions.height())) return image;
    if (!file.seek(0)) return {};
    const auto data = file.read(NEROSHOP_MAX_IMAGE_SIZE + 1);
    if (file.error() != QFile::NoError || data.size() != size) return {};
    const auto manifest = describe(Bytes(data.begin(), data.end()));
    if (!valid(manifest)) return {};

    // Two selected files can have the same basename. Use a content name for
    // new files while continuing to read old filename hashes from the DHT.
    image["name"] = QString::fromStdString(manifest.digest) + "." + QFileInfo(path).suffix().toLower();
    image["source"] = path;
    image["id"] = id;
    image["piece_size"] = int(piece_size);
    QStringList pieces;
    for (const auto& hash : manifest.pieces) pieces.append(QString::fromStdString(hash));
    image["pieces"] = pieces;
    image["data"] = data;
    return image;
}

Image submitted(const QVariantMap& draft, bool connected) {
    Image image;
    image.name = draft.value("name").toString().toStdString();
    image.source = draft.value("source").toString().toStdString();
    image.id = draft.value("id").toUInt();
    image.width = draft.value("width").toUInt();
    image.height = draft.value("height").toUInt();
    image.size = draft.value("size").toUInt();
    image.piece_size = draft.value("piece_size").toUInt();
    const auto pieces = draft.value("pieces").toStringList();
    for (const auto& piece : pieces) image.pieces.push_back(piece.toStdString());
    const auto bytes = draft.value("data").toByteArray();
    if (bytes.size() > int(NEROSHOP_MAX_IMAGE_SIZE)) return image;
    image.data.assign(bytes.begin(), bytes.end());
    if (connected && ready()) {
        const auto decoded = ImageLoader::decodeNetworkImage(image.data);
        if (!decoded.isNull() && decoded.size() == QSize(int(image.width), int(image.height)))
            share(image);
    }
    return image;
}

bool saveLocal(const QString& path, const QString& key, const QString& folder) {
    static const QRegularExpression validKey(R"(\A[0-9a-f]{64}\z)");
    if (!validKey.match(key).hasMatch()) return false;
    const auto draft = imageObject(path, 0);
    const auto bytes = draft.value("data").toByteArray();
    if (bytes.isEmpty()) return false;
    QDir root(folder);
    if (!root.mkpath(key)) return false;
    const auto directory = root.filePath(key);
    if (QFileInfo(directory).canonicalFilePath() != root.canonicalPath() + "/" + key) return false;
    QSaveFile output(directory + "/" + draft.value("name").toString());
    return output.open(QIODevice::WriteOnly) && output.write(bytes) == bytes.size() && output.commit();
}

QVariantList productImages(const QString& key, const nlohmann::json& records) {
    QVariantList images;
    if (!records.is_array()) return images;
    for (const auto& record : records) {
        if (!record.contains("id") || !record["id"].is_number_integer() ||
            record["id"] < 0 || record["id"] > std::numeric_limits<int>::max()) continue;
        const auto name = remember(key.toStdString(), record);
        if (name.empty()) continue;
        images.append(QVariantMap{{"name", QString::fromStdString(name)}, {"id", record["id"].get<int>()}});
    }
    return images;
}

QVariantMap avatarImage(const std::string& key, const nlohmann::json& record) {
    const auto name = remember(key, record);
    if (name.empty()) return {};
    QVariantMap avatar{{"name", QString::fromStdString(name)}};
    for (const auto field : {"piece_size", "size"}) {
        if (record.contains(field) && record[field].is_number_integer() &&
            record[field] > 0 && record[field] <= NEROSHOP_MAX_IMAGE_SIZE)
            avatar.insert(field, record[field].get<int>());
    }
    if (record.contains("pieces") && record["pieces"].is_array()) {
        QStringList pieces;
        for (const auto& piece : record["pieces"]) {
            if (!piece.is_string()) break;
            pieces.append(QString::fromStdString(piece.get<std::string>()));
        }
        avatar.insert("pieces", pieces);
    }
    return avatar;
}

} // namespace neroshop::images
