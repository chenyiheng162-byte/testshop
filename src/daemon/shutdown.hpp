#pragma once

#include <atomic>
#include <cerrno>
#include <csignal>
#include <poll.h>

namespace neroshop::daemon_shutdown {

// A signal can arrive on any thread. Leave locks and cleanup to the main thread.
static_assert(std::atomic<bool>::is_always_lock_free);
inline std::atomic<bool> requested{false};

inline void request(int) {
    requested.store(true, std::memory_order_relaxed);
}

inline void install() {
#ifndef _WIN32
    // Keep our child PID reserved until subprocess_join, even if the launcher
    // ignored SIGCHLD. No other thread reaps the Tor child.
    std::signal(SIGCHLD, SIG_DFL);
#endif
    std::signal(SIGINT, request);
    std::signal(SIGTERM, request);
}

inline bool wait_for_input(int fd) {
    pollfd event{fd, POLLIN, 0};
    while (!requested) {
        const int result = ::poll(&event, 1, 200);
        if (result < 0 && errno != EINTR) return false;
        if (result > 0) return !requested && (event.revents & POLLIN);
    }
    return false;
}

}
