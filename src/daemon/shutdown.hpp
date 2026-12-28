#pragma once

#include <atomic>
#include <cerrno>
#include <csignal>
#ifdef _WIN32
#include <winsock2.h>
#else
#include <poll.h>
#endif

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

#ifdef _WIN32
using Descriptor = SOCKET;
#else
using Descriptor = int;
#endif

inline bool wait_for_input(Descriptor fd) {
#ifdef _WIN32
    WSAPOLLFD event{fd, POLLIN, 0};
#else
    pollfd event{fd, POLLIN, 0};
#endif
    while (!requested) {
#ifdef _WIN32
        const int result = ::WSAPoll(&event, 1, 200);
        if (result < 0 && WSAGetLastError() != WSAEINTR) return false;
#else
        const int result = ::poll(&event, 1, 200);
        if (result < 0 && errno != EINTR) return false;
#endif
        if (result > 0) return !requested && (event.revents & POLLIN);
    }
    return false;
}

}
