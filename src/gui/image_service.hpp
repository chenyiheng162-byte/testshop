#pragma once

#include "../core/market/image.hpp"
#include "../core/protocol/p2p/image_protocol.hpp"

#include <nlohmann/json_fwd.hpp>

#include <cstdint>
#include <optional>

namespace neroshop::images {

struct RemoteImage {
    std::string host;
    Manifest manifest;
};

// The GUI starts the optional service once and stops it before provider teardown.
void start(const std::string& key_path, const std::string& database_path, std::uint16_t port = 7656);
void stop();
bool ready();

// Call only for an explicitly submitted image after checking its decoded dimensions.
bool share(Image& image);

// Return the safe legacy filename, even for records without a usable STREAM extension.
std::string remember(const std::string& key, const nlohmann::json& image);
std::optional<RemoteImage> lookup(const std::string& key, const std::string& name);

// Blocking. Called by the asynchronous image provider.
Bytes download(const RemoteImage& image);

} // namespace neroshop::images
