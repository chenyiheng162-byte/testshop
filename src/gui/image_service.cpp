#include "image_service.hpp"

#include "../core/network/image_stream.hpp"
#include "../neroshop_config.hpp"

#include <nlohmann/json.hpp>
#include <sqlite3.h>

#include <atomic>
#include <chrono>
#include <future>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <thread>

namespace neroshop::images {
namespace {

// Only local publications go into this database. A remote request never names
// a file, and downloaded images cannot become publications via a cache hit.
class Shares {
    sqlite3* db = nullptr;
    using Statement = std::unique_ptr<sqlite3_stmt, decltype(&sqlite3_finalize)>;

    Statement prepare(const char* sql, const std::string& digest) const {
        sqlite3_stmt* statement = nullptr;
        if (sqlite3_prepare_v2(db, sql, -1, &statement, nullptr) == SQLITE_OK &&
            sqlite3_bind_text(statement, 1, digest.c_str(), -1, SQLITE_TRANSIENT) == SQLITE_OK)
            return Statement(statement, sqlite3_finalize);
        sqlite3_finalize(statement);
        return Statement(nullptr, sqlite3_finalize);
    }

public:
    ~Shares() { sqlite3_close(db); }

    bool open(const std::string& path) {
        int flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX;
#ifdef SQLITE_OPEN_NOFOLLOW
        flags |= SQLITE_OPEN_NOFOLLOW;
#endif
        return sqlite3_threadsafe() && sqlite3_open_v2(path.c_str(), &db, flags, nullptr) == SQLITE_OK &&
            sqlite3_exec(db, "CREATE TABLE IF NOT EXISTS images (digest TEXT PRIMARY KEY, data BLOB NOT NULL)",
                         nullptr, nullptr, nullptr) == SQLITE_OK;
    }

    bool put(const std::string& digest, const Bytes& bytes) {
        auto stmt = prepare("INSERT OR REPLACE INTO images(digest,data) VALUES(?1,?2)", digest);
        return stmt && sqlite3_bind_blob(stmt.get(), 2, bytes.data(), static_cast<int>(bytes.size()),
                                         SQLITE_TRANSIENT) == SQLITE_OK &&
            sqlite3_step(stmt.get()) == SQLITE_DONE;
    }

    Bytes get(const std::string& digest) const {
        auto stmt = prepare("SELECT data FROM images WHERE digest=?1 AND length(data) BETWEEN 1 AND ?2", digest);
        if (!stmt || sqlite3_bind_int(stmt.get(), 2, NEROSHOP_MAX_IMAGE_SIZE) != SQLITE_OK ||
            sqlite3_step(stmt.get()) != SQLITE_ROW || sqlite3_column_type(stmt.get(), 0) != SQLITE_BLOB)
            return {};
        const auto* data = static_cast<const unsigned char*>(sqlite3_column_blob(stmt.get(), 0));
        const auto count = sqlite3_column_bytes(stmt.get(), 0);
        if (!data || count <= 0 || static_cast<std::size_t>(count) > NEROSHOP_MAX_IMAGE_SIZE) return {};
        return Bytes(data, data + count);
    }
};

Read reader(Stream& stream) {
    return [&stream](void* data, std::size_t count) { return stream.read_exact(data, count); };
}

Write writer(Stream& stream) {
    return [&stream](const void* data, std::size_t count) { return stream.write_all(data, count); };
}

struct Exchange {
    SamSession client;
    SamSession publisher;
    Shares shares;
    std::atomic<bool> stopping{false};
    std::atomic<bool> serving{false};
    std::promise<bool> startup;
    std::shared_future<bool> connected = startup.get_future().share();
    std::thread worker;

    Exchange(const std::string& key, const std::string& path, std::uint16_t port)
        : client("", port), publisher(key, port), worker([this, path] { run(path); }) {}

    ~Exchange() { stop(); }

    void stop() {
        if (stopping.exchange(true)) return;
        client.stop();
        publisher.stop();
        if (worker.joinable()) worker.join();
    }

    void run(const std::string& path) {
        try {
            // Never show a publisher the user's persistent destination on download.
            const bool online = client.start();
            startup.set_value(online);
            if (!online || stopping || !shares.open(path) || !publisher.start()) {
                if (!stopping) std::cerr << "I2P image sharing unavailable. Check SAM and restart the GUI.\n";
                return;
            }
            serving = true;
            while (!stopping && publisher.alive()) {
                auto stream = publisher.accept();
                if (!stream) {
                    std::this_thread::sleep_for(std::chrono::milliseconds(200));
                    continue;
                }
                serve([this](const auto& digest) { return shares.get(digest); },
                      reader(*stream), writer(*stream));
            }
        } catch (const std::exception&) {
            if (!stopping) std::cerr << "I2P image service stopped.\n";
        }
        serving = false;
    }
};

std::shared_ptr<Exchange> service;
std::mutex catalog_mutex;
std::map<std::pair<std::string, std::string>, RemoteImage> catalog;

bool hex_id(const std::string& id) {
    return id.size() == 64 && id.find_first_not_of("0123456789abcdef") == std::string::npos;
}

bool image_name(const std::string& name, bool legacy) {
    if ((name.size() != 68 && name.size() != 69) || name[64] != '.' ||
        !hex_id(name.substr(0, 64))) return false;
    auto ext = name.substr(65);
    for (auto& c : ext) if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
    if (ext == "jpg" || ext == "jpeg" || ext == "png") return true;
    return legacy && (ext == "bmp" || ext == "gif" || ext == "tif" || ext == "tiff" || ext == "svg");
}

std::optional<RemoteImage> parse(const nlohmann::json& image) {
    if (!image.contains("stream")) return {};
    try {
        const auto& stream = image.at("stream");
        const auto& version = stream.at("v");
        const auto& host = stream.at("host").get_ref<const std::string&>();
        const auto& digest = stream.at("sha3").get_ref<const std::string&>();
        const auto& size = image.at("size");
        const auto& length = image.at("piece_size");
        const auto& pieces = image.at("pieces");
        if (!version.is_number_integer() || version != 1 || !SamSession::valid_host(host) || !hex_id(digest) ||
            !size.is_number_integer() || size < 1 || size > NEROSHOP_MAX_IMAGE_SIZE ||
            !length.is_number_integer() || length != piece_size || !pieces.is_array() ||
            pieces.size() > (NEROSHOP_MAX_IMAGE_SIZE + piece_size - 1) / piece_size) return {};
        Manifest manifest{digest, size.get<std::size_t>(), {}};
        for (const auto& piece : pieces) {
            const auto& hash = piece.get_ref<const std::string&>();
            if (!hex_id(hash)) return {};
            manifest.pieces.push_back(hash);
        }
        if (valid(manifest)) return RemoteImage{host, std::move(manifest)};
    } catch (const nlohmann::json::exception&) {
        // Optional image data must not invalidate a listing or a user record.
    }
    return {};
}

} // namespace

void start(const std::string& key_path, const std::string& database_path, std::uint16_t port) {
    if (key_path.empty() || database_path.empty() || std::atomic_load(&service)) return;
    try {
        std::atomic_store(&service, std::make_shared<Exchange>(key_path, database_path, port));
    } catch (const std::exception&) {
        std::cerr << "Cannot start I2P image service.\n";
    }
}

void stop() {
    auto session = std::atomic_exchange(&service, std::shared_ptr<Exchange>{});
    if (session) session->stop();
}

bool ready() {
    const auto session = std::atomic_load(&service);
    return session && session->serving && session->publisher.alive();
}

bool share(Image& image) {
    image.stream_host.clear();
    image.stream_sha3.clear();
    const auto session = std::atomic_load(&service);
    if (!session || !session->serving || !image_name(image.name, false) ||
        !valid_dimensions(image.width, image.height) || image.size != image.data.size()) return false;
    const auto host = session->publisher.host();
    auto manifest = describe(image.data);
    if (!SamSession::valid_host(host) || !valid(manifest) || !session->shares.put(manifest.digest, image.data)) return false;
    image.piece_size = piece_size;
    image.pieces = std::move(manifest.pieces);
    image.stream_host = host;
    image.stream_sha3 = std::move(manifest.digest);
    return true;
}

std::string remember(const std::string& key, const nlohmann::json& image) {
    if (!hex_id(key) || !image.contains("name") || !image["name"].is_string()) return {};
    const auto& name = image["name"].get_ref<const std::string&>();
    if (!image_name(name, true)) return {};
    auto remote = image_name(name, false) ? parse(image) : std::nullopt;
    const auto id = std::make_pair(key, name);
    std::lock_guard<std::mutex> lock(catalog_mutex);
    catalog.erase(id);
    if (remote) {
        if (catalog.size() >= 4096) catalog.erase(catalog.begin());
        catalog.emplace(id, std::move(*remote));
    }
    return name;
}

std::optional<RemoteImage> lookup(const std::string& key, const std::string& name) {
    std::lock_guard<std::mutex> lock(catalog_mutex);
    auto it = catalog.find({key, name});
    if (it == catalog.end()) return {};
    return it->second;
}

Bytes download(const RemoteImage& image) {
    const auto session = std::atomic_load(&service);
    if (!session || !SamSession::valid_host(image.host) || !valid(image.manifest)) return {};
    try {
        // The first batch of listings can arrive before the SAM handshake.
        // Wait only on the provider worker. stop() cancels the handshake.
        if (session->connected.wait_for(std::chrono::seconds(31)) != std::future_status::ready ||
            !session->connected.get()) return {};
        auto stream = session->client.connect(image.host);
        if (stream) return receive(image.manifest, reader(*stream), writer(*stream));
    } catch (const std::exception&) {
        // A failed transfer is a cache miss. Never try another transport.
    }
    return {};
}

} // namespace neroshop::images
