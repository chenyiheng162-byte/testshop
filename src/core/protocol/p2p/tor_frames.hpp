#pragma once

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <vector>

namespace neroshop {

// One reader reserves a whole frame before reading its body. The charge
// follows the buffer into the worker queue, even if the peer goes away.
class TorFrames {
    using Counter = std::shared_ptr<std::atomic_size_t>;
    static constexpr std::size_t small = 64 * 1024;
    static constexpr std::size_t per_peer = 4 * 1024 * 1024;
    static constexpr std::size_t budget = 16 * 1024 * 1024;
    Counter total = std::make_shared<std::atomic_size_t>(0);

public:
    using Clock = std::chrono::steady_clock;
    static bool valid(std::uint32_t length) { return length >= 58 && length <= per_peer; }

    struct Frame {
        std::vector<uint8_t> bytes;
        const Counter total, peer;
        const std::size_t cost;

        Frame(std::size_t size, Counter total, Counter peer)
            : bytes(size), total(total), peer(peer), cost(std::max(size, small)) {
            *total += cost;
            *peer += cost;
        }
        Frame(const Frame&) = delete;
        bool large() const { return bytes.size() > small; }
        ~Frame() {
            *total -= cost;
            *peer -= cost;
        }
    };

    struct Stream {
        Counter used = std::make_shared<std::atomic_size_t>(0);
        std::uint32_t length = 0; // network order until all four bytes arrive
        std::size_t received = 0;
        Clock::time_point last;
        Clock::time_point since; // When the frame last got its space or another 10 KiB
        std::size_t mark = 0;    // Bytes received by then
        std::shared_ptr<Frame> frame;

        // Nothing new for a while in the middle of a frame.
        bool stalled(Clock::time_point now, std::chrono::seconds limit) const {
            return received && now - last >= limit;
        }
        bool expired(Clock::time_point now) const { return stalled(now, std::chrono::seconds(30)); }

        // Call after adding to received.
        void progressed(Clock::time_point now) {
            if (frame && received - mark >= 10 * 1024) {
                since = now;
                mark = received;
            }
        }

        // Ten seconds without another 10 KiB. Sending a byte now and then isn't
        // a stall, but it holds the space just the same. A fast start doesn't count.
        bool trickling(Clock::time_point now) const {
            return frame && now - since >= std::chrono::seconds(10);
        }
    };

    bool readable(Stream& s, Clock::time_point now) const {
        if (s.received < 4 || s.frame) return true;
        if (*s.used + std::max<std::size_t>(small, s.length) <= per_peer && !full(s)) return true;
        s.last = now; // Local backpressure is not a stalled sender.
        return false;
    }

    // No room left in the node-wide budget for this stream's next frame.
    bool full(const Stream& s) const {
        if (s.received < 4 || s.frame) return false;
        // Leave 4 MiB for small messages even with several large frames in flight.
        const auto limit = s.length <= small ? budget : budget - per_peer;
        return *total + std::max<std::size_t>(small, s.length) > limit;
    }

    // Recheck after select: an earlier peer in the same round may have taken the space.
    bool start(Stream& s) const {
        if (!readable(s, Clock::now())) return false;
        if (s.received == 4 && !s.frame) {
            s.frame = std::make_shared<Frame>(s.length, total, s.used);
            s.since = Clock::now();
            s.mark = s.received;
        }
        return true;
    }
};

} // namespace neroshop
