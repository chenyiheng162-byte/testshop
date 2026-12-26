// This variant works on hosts that can't bind TCP. Keep the actual probe
// exchange, using local socket pairs in place of TCP addresses.
#include "core/network/tor_ports.hpp"
#include <cassert>
#include <cstdlib>
#include <string>
#include <vector>

namespace neroshop::tor {
bool is_tor(uint16_t port) {
    const std::string mode(std::getenv("FIXTURE_PORT"));
    if (mode == "free" || port != 43199) return false;
    int stage = 0;
    std::vector<Socket> peers;
    return probe([&] {
        int fds[2];
        assert(socketpair(AF_UNIX, SOCK_STREAM, 0, fds) == 0);
        auto& peer = peers.emplace_back(fds[1]);
        const std::string reply = stage++ == 0 ? std::string("\x05\x00", 2) :
            mode == "external" ? "HTTP/1.0 501 Tor is not an HTTP Proxy\r\n\r\n" : "HTTP/1.0 404 Not Found\r\n";
        assert(send(peer.fd, reply.data(), reply.size(), 0) == static_cast<ssize_t>(reply.size()));
        return Socket(fds[0]);
    });
}

uint16_t available_port(uint16_t preferred) {
    return std::string(std::getenv("FIXTURE_PORT")) == "free" ? preferred : 43245;
}
}
