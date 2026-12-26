#pragma once

#include <chrono>
#include <cstdint>
#include <cstring>
#include <string_view>

#ifdef _WIN32
#include <winsock2.h>
#else
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

namespace neroshop::tor {

bool is_tor(uint16_t port);
uint16_t available_port(uint16_t preferred);

#ifdef _WIN32
using Handle = SOCKET;
constexpr auto invalid = INVALID_SOCKET;
#else
using Handle = int;
constexpr auto invalid = -1;
#endif

struct Socket {
    Handle fd;
    explicit Socket(Handle fd = invalid) : fd(fd) {}
    Socket(const Socket&) = delete;
    Socket(Socket&& other) noexcept : fd(other.fd) { other.fd = invalid; }
    ~Socket() {
        if (fd == invalid) return;
#ifdef _WIN32
        closesocket(fd);
#else
        close(fd);
#endif
    }

    bool wait(short event, int milliseconds) const {
        pollfd pfd{fd, event, 0};
#ifdef _WIN32
        return WSAPoll(&pfd, 1, milliseconds) > 0 && (pfd.revents & event);
#else
        return poll(&pfd, 1, milliseconds) > 0 && (pfd.revents & event);
#endif
    }

    bool exchange(std::string_view request, std::string_view expected) const {
        if (fd == invalid) return false;
#ifdef SO_NOSIGPIPE
        int on = 1;
        if (setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof(on)) != 0) return false;
#endif
#ifdef MSG_NOSIGNAL
        constexpr int flags = MSG_NOSIGNAL;
#else
        constexpr int flags = 0;
#endif
        const int size = static_cast<int>(request.size());
        if (send(fd, request.data(), size, flags) != size) return false;
        using namespace std::chrono;
        const auto deadline = steady_clock::now() + milliseconds(200);
        while (!expected.empty()) {
            auto left = duration_cast<milliseconds>(deadline - steady_clock::now()).count();
            if (left <= 0 || !wait(POLLIN, static_cast<int>(left))) return false;
            char buf[64];
            int count = recv(fd, buf, sizeof(buf), 0);
            if (count <= 0) return false;
            const auto n = expected.substr(0, count).size();
            if (std::memcmp(buf, expected.data(), n) != 0) return false;
            expected.remove_prefix(n);
        }
        return true;
    }
};

// A plain TCP listener, and even a generic SOCKS proxy, are not enough.
// Ask for no-auth SOCKS5 and check Tor's HTTP diagnostic on a fresh socket.
// Neither probe supplies a remote host, requests DNS or opens a circuit.
template<class Open>
bool probe(Open open) {
    return open().exchange({"\x05\x01\x00", 3}, {"\x05\x00", 2}) &&
           open().exchange("GET / HTTP/1.0\r\n\r\n", "HTTP/1.0 501 Tor is not an HTTP Proxy");
}

} // namespace neroshop::tor
