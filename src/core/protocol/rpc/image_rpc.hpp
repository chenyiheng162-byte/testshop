#pragma once

#include "../p2p/node.hpp"
#include "../../market/image_transfer.hpp"

#include <chrono>
#include <condition_variable>
#include <functional>
#include <map>
#include <mutex>
#include <set>

namespace neroshop::images {

inline bool provider_address(std::string_view address, std::uint32_t port) {
    return port > 0 && port <= 65535 && address.size() == 62 && address.substr(56) == ".onion" &&
           address.substr(0, 56).find_first_not_of("abcdefghijklmnopqrstuvwxyz234567") == std::string_view::npos;
}

// One download per onion at a time: the next photo of the same seller waits its turn.
// These limits and the failure history are independent of normal DHT requests.
class DownloadPool {
public:
    using Clock = std::chrono::steady_clock;
    using Time = Clock::time_point;
    explicit DownloadPool(std::function<Time()> clock = Clock::now) : now(std::move(clock)) {}
    const std::function<Time()> now;

    // An unnamed slot covers discovery and all attempts. A named slot covers
    // just one provider, including every block from that provider.
    class Slot {
    public:
        explicit Slot(DownloadPool& pool, std::string address = {},
                      const std::function<bool()>& stop = {})
            : pool(pool), address(std::move(address)) {
            std::unique_lock lock(pool.mutex);
            if (this->address.empty()) {
                if (pool.active < 8) {
                    ++pool.active;
                    acquired = true;
                }
                return;
            }
            while (pool.busy.count(this->address)) {
                if (!stop || stop()) return;
                pool.freed.wait_for(lock, std::chrono::milliseconds(50));
            }
            auto old = pool.retry.find(this->address);
            if (old != pool.retry.end()) {
                if (pool.now() < old->second) {
                    offline = true;
                    return;
                }
                pool.retry.erase(old);
            }
            acquired = pool.busy.insert(this->address).second;
        }
        void release() {
            if (!acquired) return;
            acquired = false;
            std::lock_guard lock(pool.mutex);
            if (address.empty()) --pool.active;
            else pool.busy.erase(address);
            pool.freed.notify_all();
        }
        Slot(const Slot&) = delete;
        Slot& operator=(const Slot&) = delete;
        ~Slot() { release(); }
        explicit operator bool() const { return acquired; }
        bool cooling_down() const { return offline; }
        void backoff() {
            std::lock_guard lock(pool.mutex);
            if (pool.retry.size() >= 128) {
                auto oldest = std::min_element(pool.retry.begin(), pool.retry.end(),
                    [](const auto& a, const auto& b) { return a.second < b.second; });
                pool.retry.erase(oldest);
            }
            pool.retry[address] = pool.now() + std::chrono::seconds(10);
        }
    private:
        DownloadPool& pool;
        std::string address;
        bool acquired = false;
        bool offline = false;
    };

private:
    std::mutex mutex;
    std::condition_variable freed;
    int active = 0;
    std::set<std::string> busy;
    std::map<std::string, Time> retry;
};

inline DownloadPool& daemon_downloads() {
    static DownloadPool pool;
    return pool;
}

// Only our own GUI can initiate a download. A peer can read one published chunk.
template<class Node, class Args>
std::string dispatch(Node& node, const std::string& method, const Args& args, bool ipc,
                     const std::filesystem::path& listings,
                     const std::function<bool()>& cancelled = {}, bool* offline = nullptr,
                     DownloadPool& pool = daemon_downloads()) {
    if (offline) *offline = false;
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

    const std::function<bool()> stopped = [&] {
        return !node.is_running() || (cancelled && cancelled());
    };
    DownloadPool::Slot download(pool);
    if (!download || stopped()) return {};

    // At 20 KiB/s, 2 MiB encoded as 22 base64 blocks takes 136.53 s before
    // framing and round trips. Limit both the whole transfer and each block.
    using namespace std::chrono;
    const auto deadline = pool.now() + seconds(180);
    std::set<std::string> tried;
    bool timed_out = false, answered = false;
    for (bool discover : {false, true}) {
        if (stopped() || pool.now() >= deadline || tried.size() >= 4) break;
        const auto lookup = std::min(deadline, pool.now() + seconds(15));
        const auto peers = discover ? node.send_get_providers(request.listing, lookup, stopped)
                                    : node.get_providers(request.listing);
        bool attempted = false;
        for (const auto& peer : peers) {
            if (stopped() || pool.now() >= deadline || tried.size() >= 4) break;
            if (!provider_address(peer.address, peer.port) || peer.address == node.get_address() ||
                !tried.insert(peer.address).second) continue;

            DownloadPool::Slot provider(pool, peer.address,
                                        [&] { return stopped() || pool.now() >= deadline; });
            if (!provider) {
                if (provider.cooling_down()) timed_out = true;
                continue;
            }
            attempted = true;
            bool lost = false;
            image = receive(request, [&](std::size_t offset) {
                if (stopped() || pool.now() >= deadline) return std::string{};
                const auto until = std::min(deadline, pool.now() + seconds(20));
                auto reply = node.send_get_image(peer, key->second, offset, until, stopped);
                if (!reply || pool.now() >= deadline) { // The node gives up on a late block by itself
                    lost = true;
                    return std::string{};
                }
                return std::move(*reply);
            });
            if (stopped()) return {};
            if (lost) {
                provider.backoff();
                timed_out = true;
            } else {
                answered = true;
                if (!image.empty() && pool.now() < deadline) return image;
            }
        }
        // If all known providers are busy or in backoff, do not spend another
        // discovery timeout on each of their other listings.
        if (!attempted && !tried.empty()) break;
    }
    if (offline) *offline = timed_out && !answered && !stopped();
    return {};
}

} // namespace neroshop::images
