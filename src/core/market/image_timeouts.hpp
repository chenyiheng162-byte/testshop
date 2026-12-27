#pragma once

#include <chrono>

namespace neroshop::images {

// Four network workers can ask the same seller at once. Leave time for the
// other three photos, then for the IPC reply and the local lookup/decode.
inline constexpr int network_workers = 4;
inline constexpr std::chrono::seconds transfer_timeout{180};
inline constexpr auto queue_timeout = (network_workers - 1) * transfer_timeout;
inline constexpr auto ipc_timeout = queue_timeout + transfer_timeout + std::chrono::seconds(20);
inline constexpr auto viewer_timeout = ipc_timeout + std::chrono::seconds(10);

} // namespace neroshop::images
