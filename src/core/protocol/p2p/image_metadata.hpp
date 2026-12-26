#pragma once

#include "../../market/image.hpp"

#include <nlohmann/json.hpp>

namespace neroshop::images {

// Keep local bytes and paths out of both listing and user records.
inline nlohmann::json image_metadata(const Image& image) {
    nlohmann::json result = {
        {"name", image.name}, {"size", image.size},
        {"piece_size", image.piece_size}, {"pieces", image.pieces}
    };
    if (!image.stream_host.empty() && !image.stream_sha3.empty()) {
        result["stream"] = {
            {"v", 1}, {"host", image.stream_host}, {"sha3", image.stream_sha3}
        };
    }
    return result;
}

} // namespace neroshop::images
