#pragma once

#include "../p2p/node.hpp"
#include "../../market/image_transfer.hpp"

#include <set>

namespace neroshop::images {

inline bool provider_address(std::string_view address, std::uint32_t port) {
    return port > 0 && port <= 65535 && address.size() == 62 && address.substr(56) == ".onion" &&
           address.substr(0, 56).find_first_not_of("abcdefghijklmnopqrstuvwxyz234567") == std::string_view::npos;
}

// Only our own GUI can initiate a download. A peer can read one published chunk.
template<class Node, class Args>
std::string dispatch(Node& node, const std::string& method, const Args& args, bool ipc,
                     const std::filesystem::path& listings) {
    const auto key = args.find("key");
    Request request;
    if (key == args.end() || !parse_key(key->second, request)) return {};
    const bool tor = node.get_network_type() == NetworkType::Tor;
    if (!ipc) {
        const auto offset = args.find("offset");
        if (!tor || method != "get_image" || offset == args.end()) return {};
        return serve(request, offset->second, node.get_cached(request.listing), listings);
    }
    if (method != "get") return {};
    auto image = local(request, node.get_cached(request.listing), listings);
    if (!image.empty() || !tor || args.count("local")) return image;

    using Clock = std::chrono::steady_clock;
    const auto deadline = Clock::now() + std::chrono::seconds(45);
    std::set<std::string> tried;
    for (bool discover : {false, true}) {
        if (!node.is_running() || Clock::now() >= deadline || tried.size() >= 4) break;
        // Leave time for delivery even if some of the closest nodes are offline.
        const auto lookup = std::min(deadline, Clock::now() + std::chrono::seconds(15));
        const auto peers = discover ? node.send_get_providers(request.listing, lookup)
                                    : node.get_providers(request.listing);
        for (const auto& peer : peers) {
            if (!node.is_running() || Clock::now() >= deadline || tried.size() >= 4) return {};
            if (!provider_address(peer.address, peer.port) || peer.address == node.get_address() ||
                !tried.insert(peer.address).second) continue;
            image = receive(request, [&](std::size_t offset) {
                if (!node.is_running() || Clock::now() >= deadline) return std::string{};
                return node.send_get_image(peer, key->second, offset);
            });
            if (!image.empty()) return image;
        }
    }
    return {};
}

} // namespace neroshop::images
