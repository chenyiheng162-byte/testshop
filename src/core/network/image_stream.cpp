#include "image_stream.hpp"

#ifndef _WIN32
#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <stdexcept>
#include <utility>
#include <vector>

#include <arpa/inet.h>
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

#include <openssl/evp.h>
#include <openssl/rand.h>
#include <openssl/sha.h>
#endif

namespace neroshop::images {

namespace {
constexpr char alphabet[] = "abcdefghijklmnopqrstuvwxyz234567";
}

bool SamSession::valid_host(const std::string& name) {
    return name.size() == 60 && name.compare(52, 8, ".b32.i2p") == 0 &&
           name.find_first_not_of(alphabet) == 52 && (name[51] == 'a' || name[51] == 'q');
}

SamSession::SamSession(const std::string& key_path, std::uint16_t port)
    : key_path_(key_path), port_(port) {
    if (!port_) stop();
}

SamSession::~SamSession() {
    stop();
    if (control_.joinable()) control_.join();
}

void SamSession::stop() { *cancelled_ = true; }
bool SamSession::alive() const { return ready_ && !*cancelled_; }
std::string SamSession::host() const { return alive() ? host_ : std::string{}; }

#ifdef _WIN32
// Disable the optional transfer path until private key ACLs and socket
// cancellation are implemented for Windows. Keep local images available.
bool SamSession::start() { return false; }
std::unique_ptr<Stream> SamSession::connect(const std::string&) { return {}; }
std::unique_ptr<Stream> SamSession::accept() { return {}; }
Stream::~Stream() = default;
bool Stream::read_exact(void*, std::size_t) { return false; }
bool Stream::write_all(const void*, std::size_t) { return false; }
#else

namespace {
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;
constexpr std::size_t max_line = 8192;
constexpr auto transfer_timeout = 90s;

// Never put SAM commands, replies or private destinations in logs.
void require(bool ok) {
    if (!ok) throw std::runtime_error("image stream unavailable");
}

std::string field(const std::string& line, const std::string& name) {
    const auto start = line.find(" " + name + "=");
    require(start != std::string::npos);
    const auto value = start + name.size() + 2;
    return line.substr(value, line.find(' ', value) - value);
}

// A SAM private destination starts with the public destination, including
// its variable-length certificate. Only the public bytes go into the b32.
std::string address(std::string key, bool private_key = false) {
    require(!key.empty() && key.size() <= max_line && key.size() % 4 == 0);
    const auto padding = key.back() != '=' ? 0u : (key[key.size() - 2] == '=' ? 2u : 1u);
    const auto body = key.substr(0, key.size() - padding);
    require(body.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-~") == std::string::npos);
    std::replace(key.begin(), key.end(), '-', '+');
    std::replace(key.begin(), key.end(), '~', '/');
    std::vector<unsigned char> bytes(key.size());
    const int length = EVP_DecodeBlock(bytes.data(),
        reinterpret_cast<const unsigned char*>(key.data()), static_cast<int>(key.size()));
    require(length >= 387 + static_cast<int>(padding));
    const auto size = static_cast<std::size_t>(length) - padding;
    const std::size_t end = 387 + (bytes[385] << 8) + bytes[386];
    require(private_key ? size > end : size == end);
    unsigned char hash[SHA256_DIGEST_LENGTH];
    require(SHA256(bytes.data(), end, hash) != nullptr);
    std::string host;
    unsigned int value = 0, bits = 0;
    for (auto byte : hash) {
        value = (value << 8) | byte;
        bits += 8;
        while (bits >= 5) {
            bits -= 5;
            host += alphabet[(value >> bits) & 31];
        }
    }
    if (bits) host += alphabet[(value << (5 - bits)) & 31];
    return host + ".b32.i2p";
}

struct File {
    int fd;
    ~File() { if (fd >= 0) ::close(fd); }
};

std::string load_key(const std::string& path) {
    require(path.find('\0') == std::string::npos);
    File file{::open(path.c_str(), O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC)};
    if (file.fd < 0 && errno == ENOENT) return {};
    struct stat info{};
    require(file.fd >= 0 && ::fstat(file.fd, &info) == 0 && S_ISREG(info.st_mode) &&
            info.st_uid == ::geteuid() && !(info.st_mode & 0077) &&
            info.st_size > 0 && info.st_size <= static_cast<off_t>(max_line));
    std::string key(static_cast<std::size_t>(info.st_size), '\0');
    require(::read(file.fd, key.data(), key.size()) == info.st_size);
    return key;
}

void save_key(const std::string& path, const std::string& key) {
    // Never overwrite an existing identity or publish a partially written key.
    auto temporary = path + ".XXXXXX";
    File file{::mkstemp(temporary.data())};
    require(file.fd >= 0);
    const bool saved = ::fcntl(file.fd, F_SETFD, FD_CLOEXEC) == 0
        && ::write(file.fd, key.data(), key.size()) == static_cast<ssize_t>(key.size())
        && ::fsync(file.fd) == 0 && ::link(temporary.c_str(), path.c_str()) == 0;
    require(::unlink(temporary.c_str()) == 0 && saved);
}
} // namespace

Stream::Stream(std::shared_ptr<std::atomic_bool> cancelled)
    : cancelled_(std::move(cancelled)), deadline_(Clock::now() + 30s) {}

Stream::~Stream() {
    if (fd_ >= 0) ::close(fd_);
}

bool Stream::wait_for(short events) const {
    while (!*cancelled_ && Clock::now() < deadline_) {
        pollfd pfd{fd_, events, 0};
        // Includes connect, the control socket and idle STREAM ACCEPT.
        const auto result = ::poll(&pfd, 1, 100);
        if (result > 0) return (pfd.revents & events) != 0;
        if (result < 0 && errno != EINTR) break;
    }
    return false;
}

bool Stream::read_exact(void* data, std::size_t size) {
    auto cursor = static_cast<char*>(data);
    while (size) {
        if (!wait_for(POLLIN)) return false;
        const auto n = ::recv(fd_, cursor, size, 0);
        if (n < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)) continue;
        if (n <= 0) return false;
        cursor += n;
        size -= static_cast<std::size_t>(n);
    }
    return true;
}

bool Stream::write_all(const void* data, std::size_t size) {
    auto cursor = static_cast<const char*>(data);
    while (size) {
        if (!wait_for(POLLOUT)) return false;
#ifdef SO_NOSIGPIPE
        const auto n = ::send(fd_, cursor, size, 0);
#else
        const auto n = ::send(fd_, cursor, size, MSG_NOSIGNAL);
#endif
        if (n < 0 && (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK)) continue;
        if (n <= 0) return false;
        cursor += n;
        size -= static_cast<std::size_t>(n);
    }
    return true;
}

std::string Stream::reply() {
    // Stop exactly at the newline. The peer header and binary payload may
    // arrive in the same TCP read as STREAM STATUS.
    for (;;) {
        std::string line;
        char c;
        while (true) {
            require(read_exact(&c, 1));
            if (c == '\n') break;
            require(line.size() < max_line);
            line += c;
        }
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line != "PING" && line.compare(0, 5, "PING ") != 0) return line;
        const auto pong = "PONG" + line.substr(4) + "\n";
        require(write_all(pong.data(), pong.size()));
    }
}

std::string Stream::request(const std::string& command, const std::string& expected) {
    require(write_all(command.data(), command.size()));
    auto line = reply();
    require(line.compare(0, expected.size() + 1, expected + " ") == 0);
    if (expected != "DEST REPLY") require(field(line, "RESULT") == "OK");
    return line;
}

std::unique_ptr<Stream> SamSession::open_bridge() {
    require(!*cancelled_);
    std::unique_ptr<Stream> stream(new Stream(cancelled_));
    auto& fd = stream->fd_;
#ifdef NEROSHOP_TEST_SAM_SOCKET
    fd = test_sam_socket();
#else
    fd = ::socket(AF_INET, SOCK_STREAM, 0);
#endif
    require(fd >= 0 && ::fcntl(fd, F_SETFD, FD_CLOEXEC) == 0);
    const auto flags = ::fcntl(fd, F_GETFL);
    require(flags >= 0 && ::fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0);
#ifdef SO_NOSIGPIPE
    const int on = 1;
    require(::setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof(on)) == 0);
#endif
#ifndef NEROSHOP_TEST_SAM_SOCKET
    sockaddr_in bridge{};
    bridge.sin_family = AF_INET;
    bridge.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    bridge.sin_port = htons(port_);
    if (::connect(fd, reinterpret_cast<sockaddr*>(&bridge), sizeof(bridge)) != 0) {
        require(errno == EINPROGRESS && stream->wait_for(POLLOUT));
        int error = 0;
        socklen_t size = sizeof(error);
        require(::getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) == 0 && !error);
    }
#endif
    const auto hello = stream->request("HELLO VERSION MIN=3.1 MAX=3.3\n", "HELLO REPLY");
    const auto version = field(hello, "VERSION");
    require(version == "3.1" || version == "3.2" || version == "3.3");
    return stream;
}

bool SamSession::start() try {
    if (started_.exchange(true) || *cancelled_) return false;
    unsigned char random[16];
    require(RAND_bytes(random, sizeof(random)) == 1);
    for (const auto c : random) id_ += alphabet[c & 31];
    const bool download = key_path_.empty();
    auto key = download ? std::string{} : load_key(key_path_);
    if (!key.empty()) host_ = address(key, true);
    auto control = open_bridge();
    if (download) {
        key = "TRANSIENT SIGNATURE_TYPE=7";
    } else if (key.empty()) {
        const auto generated = control->request("DEST GENERATE SIGNATURE_TYPE=7\n", "DEST REPLY");
        key = field(generated, "PRIV");
        host_ = address(key, true);
        require(address(field(generated, "PUB")) == host_);
        save_key(key_path_, key);
    }
    control->request("SESSION CREATE STYLE=STREAM ID=" + id_ + " DESTINATION=" +
                     key + " i2cp.leaseSetEncType=4,0\n", "SESSION STATUS");
    control->deadline_ = Clock::time_point::max();
    control_ = std::thread([channel = std::move(control), cancelled = cancelled_] {
        try {
            channel->reply(); // answer PING until control closes or reports a failure
        } catch (const std::exception&) {}
        *cancelled = true;
    });
    ready_ = true;
    return alive();
} catch (const std::exception&) {
    stop();
    return false;
}

std::unique_ptr<Stream> SamSession::connect(const std::string& b32) try {
    if (!alive() || !valid_host(b32)) return {};
    // Older routers need a full public destination. Resolve exclusively
    // through SAM, verifying the destination matches the advertised b32.
    const auto lookup = open_bridge()->request("NAMING LOOKUP NAME=" + b32 + "\n", "NAMING REPLY");
    const auto peer = field(lookup, "VALUE");
    require(address(peer) == b32);
    auto stream = open_bridge();
    stream->request("STREAM CONNECT ID=" + id_ + " DESTINATION=" + peer +
                    " SILENT=false\n", "STREAM STATUS");
    stream->deadline_ = Clock::now() + transfer_timeout;
    return stream;
} catch (const std::exception&) {
    return {};
}

std::unique_ptr<Stream> SamSession::accept() try {
    if (!alive() || key_path_.empty()) return {};
    auto stream = open_bridge();
    stream->request("STREAM ACCEPT ID=" + id_ + " SILENT=false\n", "STREAM STATUS");
    stream->deadline_ = Clock::time_point::max();
    const auto header = stream->reply();
    address(header.substr(0, header.find(' '))); // optional FROM_PORT and TO_PORT
    stream->deadline_ = Clock::now() + transfer_timeout;
    return stream;
} catch (const std::exception&) {
    return {};
}
#endif

} // namespace neroshop::images
