#pragma once

#include <algorithm>
#include <atomic>
#include <cstddef>
#include <cstdint>

namespace neroshop {

// The method and transaction ID are inside the frame. Bound storage before
// protobuf can tell an image reply from another DHT message.
class TorFrames {
public:
    static constexpr std::size_t budget = 16 * 1024 * 1024;
    static bool valid(std::uint32_t length) {
        return length >= 58 && length <= 4 * 1024 * 1024;
    }

    // One producer (run_tor), multiple workers. Charge small frames at least
    // 64 KiB so tiny requests cannot fill the task queue either.
    bool acquire(std::size_t length) {
        const auto bytes = cost(length);
        if (bytes > budget - queued.load()) return false;
        queued += bytes;
        return true;
    }
    void release(std::size_t length) { queued -= cost(length); }

private:
    static std::size_t cost(std::size_t length) { return std::max<std::size_t>(65536, length); }
    std::atomic<std::size_t> queued{0};
};

} // namespace neroshop
