// Force-include only in offline tests that cannot bind a loopback listener.
// Each SAM command socket uses a fresh end of an inherited Unix socket pair.
#pragma once
#include <cstdlib>
#include <mutex>
#include <sstream>

#define NEROSHOP_TEST_SAM_SOCKET 1

inline int test_sam_socket() {
    static std::mutex lock;
    std::lock_guard<std::mutex> guard(lock);
    const char* fds = std::getenv("TEST_SAM_SOCKETS");
    static std::istringstream sockets(fds ? fds : "");
    int fd;
    return sockets >> fd ? fd : -1;
}
