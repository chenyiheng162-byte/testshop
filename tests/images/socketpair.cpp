// Run the seller and buyer image handlers on separate ends of a Unix stream.
// Length-prefixed strings stand in for RPC. The cloud test covers daemon framing.
#include "core/protocol/rpc/image_rpc.hpp"
#include "core/crypto/sha3.hpp"
#include "core/tools/base64.hpp"
#include <nlohmann/json.hpp>

#include <arpa/inet.h>
#include <sys/socket.h>
#include <unistd.h>
#include <zlib.h>

#include <atomic>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

namespace {
#define CHECK(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)
using std::string;
using namespace neroshop;
namespace fs = std::filesystem;
constexpr size_t limit = 2 * 1024 * 1024;
constexpr size_t block = 96 * 1024;
constexpr size_t count = (limit + block - 1) / block;

string word(uint32_t value) {
    value = htonl(value);
    return string(reinterpret_cast<char*>(&value), sizeof(value));
}

string chunk(const string& type, const string& data) {
    const auto body = type + data;
    return word(data.size()) + body + word(crc32(0, reinterpret_cast<const Bytef*>(body.data()), body.size()));
}

// Splitting a compressed stream into more IDAT chunks adds twelve bytes per
// chunk. Adjust the row count so we can hit 2 MiB exactly without metadata.
string png() {
    constexpr size_t width = 1250, stride = width * 3 + 1;
    string pixels(stride * 559, '\0');
    for (size_t i = 0; i < pixels.size(); ++i)
        if (i % stride) pixels[i] = static_cast<char>(i + i / stride);
    for (int height = 559; height >= 548; --height) {
        const auto header = word(width) + word(height) + string("\x08\x02\0\0\0", 5);
        pixels.resize(stride * height);
        uLongf size = compressBound(pixels.size());
        string data(size, '\0');
        CHECK(compress2(reinterpret_cast<Bytef*>(data.data()), &size,
                        reinterpret_cast<const Bytef*>(pixels.data()), pixels.size(), Z_NO_COMPRESSION) == Z_OK);
        auto image = "\211PNG\r\n\032\n" + chunk("IHDR", header);
        const auto end = chunk("IEND", "");
        const size_t used = image.size() + size + end.size();
        if (used + 12 > limit || (limit - used) % 12) continue;
        const size_t chunks = (limit - used) / 12;
        for (size_t i = 0; i < chunks; ++i) {
            const auto start = i * size / chunks;
            image += chunk("IDAT", data.substr(start, (i + 1) * size / chunks - start));
        }
        return image + end;
    }
    throw std::runtime_error("could not construct a 2 MiB PNG");
}

bool send_all(int fd, const string& bytes) {
    size_t offset = 0;
    while (offset < bytes.size()) {
        const auto n = ::send(fd, bytes.data() + offset, bytes.size() - offset, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        offset += n;
    }
    return true;
}

bool read_all(int fd, char* buffer, size_t length) {
    while (length) {
        const auto n = ::recv(fd, buffer, length, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        length -= n;
        buffer += n;
    }
    return true;
}

string read_frame(int fd) {
    uint32_t length;
    if (!read_all(fd, reinterpret_cast<char*>(&length), sizeof(length))) return {};
    length = ntohl(length);
    if (!length || length > 4 * 1024 * 1024) return {};
    string bytes(length, '\0');
    return read_all(fd, bytes.data(), length) ? bytes : string{};
}

struct Listing {
    const string id = crypto::sha3_256("listing");
    const string name = crypto::sha3_256("photo") + ".png";
    const string bytes = png();
    string key, record;
    fs::path root;

    Listing() {
        const size_t piece = 1024 * 1024;
        key = "image:" + id + ":" + std::to_string(bytes.size()) + ":" + std::to_string(piece);
        std::vector<string> hashes;
        for (size_t offset = 0; offset < bytes.size(); offset += piece) {
            hashes.push_back(crypto::sha3_256(bytes.substr(offset, piece)));
            key += ":" + hashes.back();
        }
        const nlohmann::json image{{"name", name}, {"size", bytes.size()},
                                   {"piece_size", piece}, {"pieces", hashes}};
        record = nlohmann::json{{"metadata", "listing"},
                                {"product", {{"images", nlohmann::json::array({image})}}}}.dump();
        char path[] = "./image-pair-XXXXXX";
        CHECK(::mkdtemp(path));
        root = path;
        CHECK(fs::create_directory(root / id));
        std::ofstream output(root / id / name, std::ios::binary);
        CHECK((output << bytes).flush());
    }
    ~Listing() {
        std::error_code error;
        fs::remove_all(root, error);
    }
};

enum class Fault { none, corrupt, disconnect, offline, legacy };

using Args = std::map<string, string>;
using namespace std::chrono;
using Time = steady_clock::time_point;
using Cancelled = const std::function<bool()>&;
struct Endpoint {
    string listing, record;
    NetworkType get_network_type() const { return NetworkType::Tor; }
    string get_address() const { return string(56, record.empty() ? 'a' : 'b') + ".onion"; }
    bool is_running() const { return true; }
    string get_cached(const string& key) const { return key == listing ? record : ""; }
    std::deque<Peer> get_providers(const string& key) const {
        if (key != listing) return {};
        return {{string(56, 'b') + ".onion", 50881}};
    }
    std::deque<Peer> send_get_providers(const string& key, Time, Cancelled) const {
        return get_providers(key); // A failed provider should not be tried again this round.
    }
    std::function<std::optional<string>(const Peer&, const string&, size_t, Time, Cancelled)> send_get_image;
};

class Pair {
    int fd[2];
    std::thread seller;
    Endpoint buyer;

public:
    std::atomic<size_t> requests{0};
    size_t attempts = 0;
    explicit Pair(const Listing& listing, Fault fault = Fault::none) : buyer{listing.id, ""} {
        CHECK(::socketpair(AF_UNIX, SOCK_STREAM, 0, fd) == 0);
        if (fault == Fault::offline) {
            ::shutdown(fd[1], SHUT_RDWR);
            return;
        }
        seller = std::thread([this, &listing, fault] {
            Endpoint publisher{listing.id, listing.record};
            for (;;) {
                const string query = read_frame(fd[1]);
                const auto sep = query.find('\n');
                if (sep == string::npos) break;
                Args args{{"key", query.substr(0, sep)}, {"offset", query.substr(sep + 1)}};
                ++requests;
                // An old peer cannot supply a value for get_image.
                string answer = fault == Fault::legacy ? "" :
                    images::dispatch(publisher, "get_image", args, false, listing.root);
                const auto length = word(answer.size());
                if (requests == 2 && !answer.empty()) {
                    if (fault == Fault::corrupt) answer[0] = answer[0] == 'A' ? 'B' : 'A';
                    if (fault == Fault::disconnect) {
                        send_all(fd[1], length + answer.substr(0, answer.size()/2));
                        break;
                    }
                }
                if (!send_all(fd[1], length + answer)) break;
            }
            ::shutdown(fd[1], SHUT_RDWR);
        });
    }
    ~Pair() {
        ::shutdown(fd[0], SHUT_RDWR);
        if (seller.joinable()) seller.join();
        for (int socket : fd) ::close(socket);
    }
    string fetch(const string& key) {
        const auto start = attempts;
        buyer.send_get_image = [this, start](const Peer&, const string& requested, size_t offset, Time, Cancelled) -> string {
            ++attempts;
            CHECK(attempts - start <= count); // Bail out even if a regression keeps retrying.
            const string payload = requested + '\n' + std::to_string(offset);
            if (!send_all(fd[0], word(payload.size()) + payload)) return {};
            return read_frame(fd[0]);
        };
        return images::dispatch(buyer, "get", Args{{"key", key}}, true, {});
    }
};
} // namespace

int main(int argc, char** argv) try {
    std::signal(SIGPIPE, SIG_IGN);
    const Listing photo;
    const string expected = neroshop::base64_encode(photo.bytes);
    CHECK(neroshop::base64_decode(expected) == photo.bytes);
    CHECK(photo.bytes.size() == limit);
    CHECK(images::without_metadata(photo.bytes) == photo.bytes);
    int runs = 0;
    auto run = [&](const char* name, auto test) {
        if (argc == 1 || argv[1] == string(name)) {
            std::cout << "Running " << name << std::endl;
            test();
            ++runs;
        }
    };
    run("large", [&] {
        Pair peers(photo);
        CHECK(peers.fetch(photo.key) == expected);
        CHECK(peers.requests == count);
    });
    run("corrupt", [&] {
        Pair peers(photo, Fault::corrupt);
        CHECK(peers.fetch(photo.key).empty());
        CHECK(peers.requests >= 2);
    });
    run("disconnect", [&] {
        Pair peers(photo, Fault::disconnect);
        CHECK(peers.fetch(photo.key).empty());
        CHECK(peers.attempts == 2 && peers.requests == 2);
        CHECK(Pair(photo).fetch(photo.key) == expected);
    });
    run("offline", [&] {
        Pair away(photo, Fault::offline);
        CHECK(away.fetch(photo.key).empty());
        CHECK(away.attempts == 1);
        CHECK(Pair(photo).fetch(photo.key) == expected);
    });
    run("repeat", [&] {
        Pair peers(photo);
        CHECK(peers.fetch(photo.key) == expected);
        CHECK(peers.fetch(photo.key) == expected);
        CHECK(peers.requests == 2 * count);
    });
    run("legacy", [&] {
        Pair peers(photo, Fault::legacy);
        CHECK(peers.fetch(photo.key).empty());
        CHECK(peers.requests == 1 && peers.attempts == 1);
    });
    // Fake the wire clock without a two-minute sleep. No loopback framing,
    // request latency or Tor overhead is charged here, only base64 data.
    run("slow", [&] {
        Time now{};
        images::DownloadPool pool{[&] { return now; }};
        Endpoint buyer{photo.id, ""};
        size_t transferred = 0, calls = 0;
        buyer.send_get_image = [&](const Peer&, const string&, size_t offset, Time deadline, Cancelled) {
            CHECK(offset == block * calls++);
            CHECK(deadline == now + seconds(20));
            auto answer = base64_encode(photo.bytes.substr(offset, block));
            transferred += answer.size();
            now = Time{} + microseconds((transferred * 1000000LL + 20479) / 20480);
            return answer;
        };
        CHECK(images::dispatch(buyer, "get", Args{{"key", photo.key}}, true, {}, {}, nullptr, pool) == expected);
        CHECK(calls == 22 && transferred == 2796204);
        CHECK(now == Time{} + microseconds(136533399));
    });
    run("deadline", [&] {
        Time now{};
        images::DownloadPool pool{[&] { return now; }};
        Endpoint buyer{photo.id, ""};
        const Args query{{"key", photo.key}};
        size_t calls = 0;
        bool offline = false;
        buyer.send_get_image = [&](const Peer&, const string&, size_t offset, Time deadline, Cancelled) {
            CHECK(deadline == now + seconds(20));
            ++calls;
            if (calls == count) now = Time{} + seconds(180); // even a complete final block can arrive too late
            return base64_encode(photo.bytes.substr(offset, block));
        };
        CHECK(images::dispatch(buyer, "get", query, true, {}, {}, &offline, pool).empty());
        CHECK(calls == count && offline);

        now += seconds(10);
        const Time limit = now + seconds(180);
        calls = 0;
        buyer.send_get_image = [&](const Peer&, const string&, size_t offset, Time deadline, Cancelled) {
            CHECK(deadline == std::min(now + seconds(20), limit));
            ++calls;
            now += seconds(11); // every block on time, whole image too slow
            return base64_encode(photo.bytes.substr(offset, block));
        };
        CHECK(images::dispatch(buyer, "get", query, true, {}, {}, &offline, pool).empty());
        CHECK(calls == 17 && offline);
    });
    run("cancel", [&] {
        Endpoint buyer{photo.id, ""};
        size_t calls = 0;
        bool cancelled = false, offline = true;
        buyer.send_get_image = [&](const Peer&, const string&, size_t offset, Time, Cancelled check) {
            CHECK(!check());
            if (++calls == 2) cancelled = true;
            return base64_encode(photo.bytes.substr(offset, block));
        };
        const Args query{{"key", photo.key}};
        const auto stop = [&] { return cancelled; };
        CHECK(images::dispatch(buyer, "get", query, true, {}, stop, &offline).empty());
        CHECK(calls == 2 && !offline);
        CHECK(images::dispatch(buyer, "get", query, true, {}, stop, &offline).empty());
        CHECK(calls == 2 && !offline);
        cancelled = false;
        CHECK(images::dispatch(buyer, "get", query, true, {}, stop, &offline) == expected);
    });
    CHECK(runs);
    std::cout << runs << " socketpair cases passed\n";
    return 0;
} catch (const std::exception& error) {
    std::cerr << "FAIL " << error.what() << '\n';
    return 1;
}
