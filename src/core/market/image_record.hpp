#pragma once

#include "image.hpp"
#include "image_validation.hpp"

#include <nlohmann/json.hpp>
#include <optional>
#include <limits>

namespace neroshop::images {

inline nlohmann::json record(const Image& image) {
    return {{"name", image.name}, {"id", image.id}, {"size", image.size},
            {"piece_size", image.piece_size}, {"pieces", image.pieces}};
}

inline void write_product_images(nlohmann::json& product, const std::vector<Image>& originals,
                                 const std::optional<Image>& thumbnail) {
    for (const auto& image : originals) product["images"].push_back(record(image));
    if (thumbnail) product["thumbnail_image"] = record(*thumbnail);
}

// The whole JPEG fits in one piece. Its digest also determines the only allowed filename.
inline std::optional<Image> describe_thumbnail(const std::string& bytes) {
    if (inspect(bytes, true) != Format::Jpeg || without_metadata(bytes) != bytes) return {};
    const auto digest = crypto::sha3_256(bytes);
    if (!valid_digest(digest)) return {};
    Image image{};
    image.name = digest + ".jpg";
    image.size = bytes.size();
    image.piece_size = thumbnail_limit;
    image.pieces = {digest};
    return image;
}

inline std::optional<Manifest> read_manifest(const nlohmann::json& item, bool thumbnail = false) {
    if (!item.contains("size") || !item["size"].is_number_integer() ||
        item["size"] <= 0 || item["size"] > NEROSHOP_MAX_IMAGE_SIZE ||
        !item.contains("piece_size") || !item["piece_size"].is_number_integer() ||
        item["piece_size"] <= 0 || item["piece_size"] > NEROSHOP_MAX_IMAGE_SIZE ||
        !item.contains("pieces") || !item["pieces"].is_array() ||
        item["pieces"].size() > (thumbnail ? 1u : 128u)) return {};
    Manifest m{item["size"].get<std::size_t>(), item["piece_size"].get<std::size_t>(), {}, thumbnail};
    for (const auto& piece : item["pieces"]) {
        if (!piece.is_string() || !valid_digest(piece.get_ref<const std::string&>())) return {};
        m.pieces.push_back(piece.get<std::string>());
    }
    if (!valid(m)) return {};
    if (thumbnail && (!item.contains("id") || !item["id"].is_number_integer() || item["id"] != 0 ||
                      !item.contains("name") || item["name"] != m.pieces.front() + ".jpg")) return {};
    return m;
}

inline std::optional<Image> read_record(const nlohmann::json& item, bool thumbnail = false) {
    const auto m = read_manifest(item, thumbnail);
    if (!m || !item.contains("name") || !item["name"].is_string() ||
        !item.contains("id") || !item["id"].is_number_integer() || item["id"] < 0 ||
        item["id"] > std::numeric_limits<int>::max()) return {};
    Image image{};
    image.name = item["name"].get<std::string>();
    image.id = item["id"].get<unsigned>();
    image.size = m->size;
    image.piece_size = m->piece_size;
    image.pieces = m->pieces;
    return image;
}

} // namespace neroshop::images
