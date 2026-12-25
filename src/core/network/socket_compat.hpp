#pragma once

#ifndef SOCKET_COMPAT_HPP_NEROSHOP
#define SOCKET_COMPAT_HPP_NEROSHOP

// The networking code is written against POSIX sockets and keeps descriptors in an int.
// On POSIX systems this header only adds close_socket(). On Windows it also provides the
// calls that Winsock lacks or that behave differently there, so the callers stay the same.

#if defined(_WIN32)
#include <winsock2.h> // core header for Winsock2
#include <ws2tcpip.h> // header for TCP/IP protocols
#include <iphlpapi.h> // header for IP helper functions
#undef interface // a COM macro that iphlpapi.h brings in. monero has a struct of that name
#include <sys/types.h> // ssize_t
#include <cerrno>
#include <type_traits>

#ifndef SHUT_RDWR
#define SHUT_RD   SD_RECEIVE
#define SHUT_WR   SD_SEND
#define SHUT_RDWR SD_BOTH
#endif
#ifndef F_GETFL
#define F_GETFL 3
#define F_SETFL 4
#endif
#ifndef O_NONBLOCK
#define O_NONBLOCK 0x0800
#endif
#ifndef MSG_NOSIGNAL
#define MSG_NOSIGNAL 0 // Windows has no SIGPIPE
#endif
#ifndef MSG_DONTWAIT
#define MSG_DONTWAIT 0x40000000 // see recv() below
#endif
#ifndef SO_REUSEPORT
#define SO_REUSEPORT 0 // see setsockopt() below
#endif

namespace neroshop {

// Winsock must be started before the first socket call
struct WinsockInit {
    WinsockInit() { WSADATA data; WSAStartup(MAKEWORD(2, 2), &data); }
    ~WinsockInit() { WSACleanup(); }
};
inline const WinsockInit winsock_init;

inline int close_socket(int fd) { return ::closesocket(fd); }

// Winsock reports errors through WSAGetLastError(), the callers look at errno
inline int winsock_errno(int error) {
    switch (error) {
        case WSAEWOULDBLOCK:  return EAGAIN;
        case WSAETIMEDOUT:    return EAGAIN; // SO_RCVTIMEO and SO_SNDTIMEO expired
        case WSAEINTR:        return EINTR;
        case WSAEBADF:
        case WSAENOTSOCK:     return EBADF;
        case WSAEINVAL:       return EINVAL;
        case WSAEACCES:       // the port belongs to a socket with SO_EXCLUSIVEADDRUSE
        case WSAEADDRINUSE:   return EADDRINUSE;
        case WSAEADDRNOTAVAIL: return EADDRNOTAVAIL;
        case WSAENOTCONN:     return ENOTCONN;
        case WSAESHUTDOWN:    return EPIPE;
        case WSAECONNABORTED:
        case WSAECONNRESET:   return ECONNRESET;
        case WSAECONNREFUSED: return ECONNREFUSED;
        case WSAEHOSTUNREACH: return EHOSTUNREACH;
        case WSAENETUNREACH:  return ENETUNREACH;
        case WSAEMSGSIZE:     return EMSGSIZE;
        default:              return EIO;
    }
}

template <typename T>
inline T winsock_result(T result) {
    if (result < 0) errno = winsock_errno(WSAGetLastError());
    return result;
}

} // namespace neroshop

// The overloads below take the descriptor as an int, so they are preferred over the Winsock
// functions (which take a SOCKET) by our code only

template <typename T, typename Size>
inline ssize_t send(int fd, const T* buf, Size len, int flags) {
    return neroshop::winsock_result<ssize_t>(::send(static_cast<SOCKET>(fd), reinterpret_cast<const char*>(buf), static_cast<int>(len), flags));
}

template <typename T, typename Size>
inline ssize_t recv(int fd, T* buf, Size len, int flags) {
    if (flags & MSG_DONTWAIT) {
        WSAPOLLFD pfd = { static_cast<SOCKET>(fd), POLLIN, 0 };
        if (::WSAPoll(&pfd, 1, 0) == 0) {
            errno = EAGAIN;
            return -1;
        }
        flags &= ~MSG_DONTWAIT;
    }
    return neroshop::winsock_result<ssize_t>(::recv(static_cast<SOCKET>(fd), reinterpret_cast<char*>(buf), static_cast<int>(len), flags));
}

template <typename T, typename Size>
inline ssize_t sendto(int fd, const T* buf, Size len, int flags, const struct sockaddr* addr, socklen_t addr_len) {
    return neroshop::winsock_result<ssize_t>(::sendto(static_cast<SOCKET>(fd), reinterpret_cast<const char*>(buf), static_cast<int>(len), flags, addr, addr_len));
}

template <typename T, typename Size>
inline ssize_t recvfrom(int fd, T* buf, Size len, int flags, struct sockaddr* addr, socklen_t* addr_len) {
    int result = ::recvfrom(static_cast<SOCKET>(fd), reinterpret_cast<char*>(buf), static_cast<int>(len), flags, addr, addr_len);
    if (result < 0) {
        // On a UDP socket this only means that an earlier datagram was refused. POSIX does not report it here
        int error = WSAGetLastError();
        errno = (error == WSAECONNRESET) ? EAGAIN : neroshop::winsock_errno(error);
    }
    return result;
}

inline int connect(int fd, const struct sockaddr* addr, socklen_t addr_len) {
    int result = ::connect(static_cast<SOCKET>(fd), addr, addr_len);
    if (result < 0) {
        int error = WSAGetLastError();
        errno = (error == WSAEWOULDBLOCK) ? EINPROGRESS : ((error == WSAETIMEDOUT) ? ETIMEDOUT : neroshop::winsock_errno(error));
    }
    return result;
}

inline int bind(int fd, const struct sockaddr* addr, socklen_t addr_len) {
    // Without this option Windows lets 0.0.0.0:port and 127.0.0.1:port be bound at the same time,
    // so a port that is already in use would look free
    BOOL exclusive = TRUE;
    ::setsockopt(static_cast<SOCKET>(fd), SOL_SOCKET, SO_EXCLUSIVEADDRUSE, reinterpret_cast<const char*>(&exclusive), sizeof(exclusive));
    return neroshop::winsock_result(::bind(static_cast<SOCKET>(fd), addr, addr_len));
}

inline int accept(int fd, struct sockaddr* addr, socklen_t* addr_len) {
    SOCKET client = ::accept(static_cast<SOCKET>(fd), addr, addr_len);
    if (client == INVALID_SOCKET) {
        errno = neroshop::winsock_errno(WSAGetLastError());
        return -1;
    }
    u_long nonblocking = 0; // On Windows the new socket inherits this from the listening one
    ::ioctlsocket(client, FIONBIO, &nonblocking);
    return static_cast<int>(client);
}

template <typename T>
inline int setsockopt(int fd, int level, int option, const T* value, socklen_t len) {
    if constexpr (std::is_same_v<T, struct timeval>) { // SO_RCVTIMEO and SO_SNDTIMEO take milliseconds
        DWORD timeout_ms = static_cast<DWORD>(value->tv_sec * 1000 + value->tv_usec / 1000);
        return neroshop::winsock_result(::setsockopt(static_cast<SOCKET>(fd), level, option, reinterpret_cast<const char*>(&timeout_ms), sizeof(timeout_ms)));
    }
    // On Windows SO_REUSEADDR lets two programs listen on the same port. A port in TIME_WAIT can be bound without it
    if (level == SOL_SOCKET && option == SO_REUSEADDR) return 0;
    return neroshop::winsock_result(::setsockopt(static_cast<SOCKET>(fd), level, option, reinterpret_cast<const char*>(value), len));
}

template <typename T>
inline int getsockopt(int fd, int level, int option, T* value, socklen_t* len) {
    return neroshop::winsock_result(::getsockopt(static_cast<SOCKET>(fd), level, option, reinterpret_cast<char*>(value), len));
}

inline int fcntl(int fd, int command, int flags = 0) { // O_NONBLOCK only
    if (command != F_SETFL) return 0; // Winsock cannot tell. Sockets start as blocking
    u_long nonblocking = (flags & O_NONBLOCK) ? 1 : 0;
    return neroshop::winsock_result(::ioctlsocket(static_cast<SOCKET>(fd), FIONBIO, &nonblocking));
}

inline int poll(struct pollfd* fds, unsigned long count, int timeout_ms) {
    return neroshop::winsock_result(::WSAPoll(fds, count, timeout_ms));
}

#else // POSIX
#include <unistd.h> // close

namespace neroshop {
inline int close_socket(int fd) { return ::close(fd); }
}
#endif

#endif
