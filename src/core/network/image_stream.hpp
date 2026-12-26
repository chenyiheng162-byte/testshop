#pragma once

#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <thread>

namespace neroshop::images {

// One binary transfer per stream. Discard the stream after any failed I/O.
class Stream {
public:
    ~Stream();
    Stream(const Stream&) = delete;
    Stream& operator=(const Stream&) = delete;
    bool read_exact(void* data, std::size_t size);
    bool write_all(const void* data, std::size_t size);

private:
    friend class SamSession;
    explicit Stream(std::shared_ptr<std::atomic_bool> cancelled);
    bool wait_for(short events) const;
    std::string reply();
    std::string request(const std::string& command, const std::string& expected);

    int fd_ = -1;
    std::shared_ptr<std::atomic_bool> cancelled_;
    std::chrono::steady_clock::time_point deadline_;
};

// Separate from the daemon's DATAGRAM identity. An empty path creates a
// transient download-only session. Start once on a worker thread. stop()
// cancels pending I/O on all streams. Join callers before destruction.
class SamSession {
public:
    explicit SamSession(const std::string& key_path, std::uint16_t port = 7656);
    ~SamSession();
    bool start();
    bool alive() const;
    static bool valid_host(const std::string& name);
    std::string host() const;
    std::unique_ptr<Stream> connect(const std::string& b32);
    std::unique_ptr<Stream> accept();
    void stop();

private:
    std::unique_ptr<Stream> open_bridge();
    const std::string key_path_;
    const std::uint16_t port_;
    std::string id_;
    std::string host_;
    std::atomic_bool started_{false}, ready_{false};
    std::shared_ptr<std::atomic_bool> cancelled_ = std::make_shared<std::atomic_bool>(false);
    std::thread control_;
};

} // namespace neroshop::images
