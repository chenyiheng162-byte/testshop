#pragma once

#include <cerrno>
#include <cstdlib>
#include <limits>
#ifndef _WIN32
#include <signal.h>
#include <sys/types.h>
#endif

namespace neroshop {

// Only the GUI's detached child has a launcher. A standalone daemon may
// wait indefinitely for a first client. Signal zero never stops a process.
inline bool launcher_exited(const char* text) {
#ifndef _WIN32
    if (!text || !*text) return false;
    char* end = nullptr;
    errno = 0;
    long pid = std::strtol(text, &end, 10);
    if (errno || *end || pid <= 0 || pid > std::numeric_limits<pid_t>::max()) return false;
    return ::kill(static_cast<pid_t>(pid), 0) == -1 && errno == ESRCH;
#else
    return false;
#endif
}

} // namespace neroshop
