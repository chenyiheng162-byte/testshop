#include "tor_ports.hpp"

#include <stdexcept>
#ifndef _WIN32
#include <fcntl.h>
#include <netinet/in.h>
#endif

namespace neroshop::tor {
namespace {

#ifdef _WIN32
using Length = int;
#else
using Length = socklen_t;
#endif

sockaddr_in loopback(uint16_t port) {
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    return addr;
}

Socket connect_local(uint16_t port) {
    Socket sock(socket(AF_INET, SOCK_STREAM, 0));
    if (sock.fd == invalid) return Socket();
#ifdef _WIN32
    u_long nonblocking = 1;
    if (ioctlsocket(sock.fd, FIONBIO, &nonblocking) != 0) return Socket();
#else
    if (fcntl(sock.fd, F_SETFL, O_NONBLOCK) < 0) return Socket();
#endif
    auto addr = loopback(port);
    if (connect(sock.fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0) return sock;
    if (!sock.wait(POLLOUT, 200)) return Socket();
    int error = 0;
    Length size = sizeof(error);
    if (getsockopt(sock.fd, SOL_SOCKET, SO_ERROR, reinterpret_cast<char*>(&error), &size) != 0 || error)
        return Socket();
    return sock;
}

} // namespace

bool is_tor(uint16_t port) {
    return probe([port] { return connect_local(port); });
}

uint16_t available_port(uint16_t preferred) {
    Socket sock(socket(AF_INET, SOCK_STREAM, 0));
    auto addr = loopback(preferred);
    if (bind(sock.fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        addr.sin_port = 0; // Let the OS choose a free loopback port.
        if (bind(sock.fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0)
            throw std::runtime_error("No available Tor SOCKS port");
    }
    Length size = sizeof(addr);
    if (getsockname(sock.fd, reinterpret_cast<sockaddr*>(&addr), &size) != 0)
        throw std::runtime_error("Could not determine Tor SOCKS port");
    return ntohs(addr.sin_port);
}

} // namespace neroshop::tor
