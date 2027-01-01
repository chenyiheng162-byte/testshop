// Only preloaded in the two buyer processes. Both Client::send and
// Socks5Client::send offer the complete message on their first send(2).
// Decode before forwarding (a later short-write continuation isn't a new
// request). Never log onion addresses, unrelated fields or replies.
#include "observer.pb.h"

#include <arpa/inet.h>
#include <atomic>
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <fcntl.h>
#include <string>
#include <sys/socket.h>
#include <unistd.h>

namespace {
int output = -1;
bool tor = false;

__attribute__((constructor)) void init_trace() {
    const char* path = getenv("PHOTO_TRACE");
    if (!path) return;
    tor = getenv("CLICK_SOCKET") == nullptr;
    unsetenv("LD_PRELOAD"); // in particular, never follow the daemon into Tor
    output = open(path, O_CREAT | O_WRONLY | O_APPEND | O_CLOEXEC, 0600);
    if (output < 0) _exit(120);
}

void record(const std::string& line) {
    if (write(output, line.data(), line.size()) != ssize_t(line.size())) _exit(121);
}

void observe(const unsigned char* bytes, size_t size) {
    if (tor) {
        // Node::frame_tor_message: big-endian length, sender (56 + 2), protobuf.
        if (size <= 62) return;
        uint32_t length;
        memcpy(&length, bytes, sizeof(length));
        if (ntohl(length) != size - 4) return;
        bytes += 62;
        size -= 62;
    }
    if (!size || bytes[0] != 0x0a || size > 16 * 1024 * 1024) return;
    observer::DhtMessage msg;
    if (!msg.ParseFromArray(bytes, int(size)) || !msg.has_query()) return;
    const auto& q = msg.query();
    static std::atomic<bool> active{false};
    if (!active.exchange(true)) record("active\n");
    const auto& args = q.args();
    const auto key = args.find("key");
    if (q.query() != "get_image" && (q.query() != "get" || key == args.end() ||
                                    key->second.compare(0, 6, "image:") != 0)) return;
    if (key == args.end() || key->second.find_first_not_of("image:thumb0123456789abcdef") != std::string::npos)
        return record("invalid\n");
    const auto offset = args.find("offset");
    if (tor) {
        if (q.query() != "get_image" || offset == args.end() ||
            offset->second.find_first_not_of("0123456789") != std::string::npos) return record("invalid\n");
        record(offset->second + " " + key->second + "\n");
    } else {
        if (q.query() != "get") return record("invalid\n");
        record((args.count("local") ? "local " : "remote ") + key->second + "\n");
    }
}
}

extern "C" ssize_t send(int fd, const void* data, size_t size, int flags) {
    static const auto forward = reinterpret_cast<decltype(&send)>(dlsym(RTLD_NEXT, "send"));
    const int saved = errno;
    if (output >= 0 && data) observe(static_cast<const unsigned char*>(data), size);
    errno = saved;
    return forward(fd, data, size, flags);
}
