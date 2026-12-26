#include "gui/image_service.hpp"
#include "core/protocol/p2p/image_metadata.hpp"

#include <chrono>
#include <iostream>
#include <stdexcept>
#include <thread>

using namespace neroshop::images;
using neroshop::Image;
using nlohmann::json;

#define CHECK(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)

namespace {
const std::string key(64, '3');
const std::string name = std::string(64, 'b') + ".jpg";

void records() {
    Image image;
    image.name = name;
    image.source = "/private/not-a-public-path";
    image.data = {17, 42};
    image.width = image.height = 1;
    image.size = 2;
    image.piece_size = 16384;
    const auto manifest = describe(image.data);
    image.pieces = manifest.pieces;
    CHECK(!share(image)); // Requires explicit startup.
    const auto legacy = image_metadata(image);
    CHECK(legacy.size() == 4 && legacy.at("piece_size") == 16384);
    CHECK(legacy.at("name") == name && legacy.at("pieces") == image.pieces);
    CHECK(legacy.at("size") == image.size);
    CHECK(!legacy.contains("stream") && !legacy.contains("source") && !legacy.contains("data"));
    CHECK(remember(key, legacy) == name && !lookup(key, name));

    auto record = legacy;
    record["piece_size"] = piece_size;
    const auto host = std::string(52, 'a') + ".b32.i2p";
    record["stream"] = {{"v", 1}, {"host", host}, {"sha3", manifest.digest}};
    CHECK(remember(key, record) == name);
    auto remote = lookup(key, name);
    CHECK(remote && remote->host == host && verify(remote->manifest, image.data));
    CHECK(download(*remote).empty());
    CHECK(remember(key, legacy) == name && !lookup(key, name));
    for (auto bad : std::vector<json>{
             nullptr, "abc", json::array(), {{"name", true}}, {{"name", "../secret"}},
             {{"name", name + "?extra"}}, {{"name", std::string(64, 'a') + ".exe"}}}) {
        CHECK(remember(key, bad).empty());
    }
    CHECK(remember("../" + key, record).empty());
    for (auto change : std::vector<json>{
            {{"size", -1}}, {{"size", 2.5}}, {{"size", 4294967298ULL}}, {{"size", "2"}},
            {{"piece_size", 16384}}, {{"piece_size", 524288.0}},
            {{"pieces", 2}}, {{"pieces", {true}}}, {{"pieces", json::array()}},
            {{"stream", true}}, {{"stream", {{"v", 2}}}}, {{"stream", {{"v", 1.0}}}},
            {{"stream", {{"sha3", nullptr}}}}, {{"stream", {{"host", "example.org"}}}},
            {{"stream", {{"host", host + "\n"}}}}, {{"stream", {{"host", "0" + host.substr(1)}}}}}) {
        remember(key, record);
        CHECK(lookup(key, name));
        auto bad = record;
        bad.merge_patch(change);
        CHECK(remember(key, bad) == name && !lookup(key, name));
    }
}

void exchange(unsigned short port, const std::string& host, const std::string& mode) {
    Image image;
    image.name = name;
    image.width = 1600;
    image.height = 1600;
    image.source = "not-a-path";
    image.data.resize(piece_size + 317);
    for (std::size_t i = 0; i < image.data.size(); ++i) image.data[i] = i % 251;
    image.size = image.data.size();
    const auto manifest = describe(image.data);

    start("image.key", "shared.sqlite3", port);
    if (mode == "early") {
        CHECK(download({host, manifest}) == image.data);
        stop();
        return;
    }
    for (int n = 0; !ready() && n < 300; ++n) std::this_thread::sleep_for(std::chrono::milliseconds(10));
    CHECK(ready());
    image.height = 1601;
    CHECK(!share(image));
    image.height = 1600;
    image.name = std::string(64, 'b') + ".gif";
    CHECK(!share(image));
    image.name = name;
    if (mode == "publish") {
        CHECK(share(image));
        auto record = image_metadata(image);
        CHECK(record.size() == 5);
        CHECK(record.at("piece_size") == piece_size && record.at("pieces") == manifest.pieces);
        CHECK(record.at("stream").at("sha3") == manifest.digest);
        CHECK(record.at("stream").at("host") == host);
        CHECK(remember(key, record) == name);
        CHECK(lookup(key, name)->manifest.digest == manifest.digest);
    }
    CHECK(download({host, manifest}) == (mode == "missing" ? Bytes{} : image.data));
    stop();
    CHECK(!ready() && download({host, manifest}).empty());
}
}

int main(int argc, char** argv) {
    records();
    if (argc == 4) exchange(static_cast<unsigned short>(std::stoi(argv[1])), argv[2], argv[3]);
    std::cout << "Image service tests passed\n";
}
