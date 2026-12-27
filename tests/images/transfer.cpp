#include "core/market/image_transfer.hpp"
#include "core/crypto/sha3.hpp"
#include "core/tools/base64.hpp"
#include <nlohmann/json.hpp>

#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

using namespace neroshop::images;
using nlohmann::json;
namespace fs = std::filesystem;

#define CHECK(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)

int main(int argc, char** argv) try {
    CHECK(argc == 2); // A fresh directory under the test runner's working tree
    const fs::path root = argv[1];
    CHECK(fs::create_directory(root));
    const std::string listing(64, 'a');
    const std::string name = std::string(64, 'b') + ".png";
    const std::string encoded = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptV"
                                "AAAACklEQVR4nGNoAAAAggCBd81ytgAAAABJRU5ErkJggg==";
    const auto bytes = neroshop::base64_decode(encoded);
    const auto digest = neroshop::crypto::sha3_256(bytes);
    const std::string suffix = ":67:16384:" + digest;
    const std::string key = "image:" + listing + suffix;
    Request req;
    for (const auto& bad : {std::string(), listing + suffix, "images:" + listing + suffix,
                            "image:" + listing.substr(1) + suffix, "image:" + listing + "/" + suffix,
                            "image:" + listing.substr(3) + "../" + suffix, key + ":", key + "\n"}) {
        CHECK(!parse_key(bad, req));
    }
    CHECK(parse_key(key, req));
    CHECK(req.listing == listing && req.manifest.size == 67 && req.manifest.pieces.front() == digest);

    const json image = {{"name", name}, {"size", 67}, {"piece_size", 16384}, {"pieces", {digest}}};
    auto record = [](const json& item) {
        return json{{"metadata", "listing"}, {"product", {{"images", json::array({item})}}}}.dump();
    };
    const auto cached = record(image);
    const auto folder = root / listing;
    const auto file = folder / name;
    CHECK(fs::create_directory(folder));
    CHECK(local(req, cached, root).empty());
    auto write = [&](const std::string& data) {
        CHECK(std::ofstream(file, std::ios::binary).write(data.data(), data.size()));
    };
    write(bytes);
    CHECK(local(req, cached, root) == encoded);
    CHECK(serve(req, "0", cached, root) == encoded);
    for (const auto* offset : {"", "00", "-1", "+0", "1", "98304", "0 ", "0x0", "18446744073709551616"}) {
        CHECK(serve(req, offset, cached, root).empty());
    }
    for (const auto& invalid : {std::string(), std::string("["), std::string("null"), record(nullptr),
                                record(json::array()), json{{"product", image}}.dump()}) {
        CHECK(local(req, invalid, root).empty());
    }
    auto wrong_type = json::parse(cached);
    wrong_type["metadata"] = "user";
    CHECK(local(req, wrong_type.dump(), root).empty());
    fs::copy_file(file, root / name);
    for (const auto& basename : {std::string(64, 'a') + ".bmp", std::string(64, 'g') + ".png"}) {
        fs::copy_file(file, folder / basename);
        auto wrong_name = image;
        wrong_name["name"] = basename;
        CHECK(local(req, record(wrong_name), root).empty());
    }
    for (const json& patch : std::vector<json>{
            {{"name", "../" + name}}, {{"name", (root / name).string()}}, {{"name", true}},
            {{"name", name + std::string(1, '\0')}}, {{"name", nullptr}},
            {{"size", 66}}, {{"size", 67.0}}, {{"piece_size", 16384.0}}, {{"piece_size", 32768}},
            {{"pieces", {listing}}}, {{"pieces", nullptr}}, {{"pieces", {true}}}}) {
        auto invalid = image;
        invalid.merge_patch(patch);
        CHECK(local(req, record(invalid), root).empty());
    }

    // Each check is independent of the buyer's own hash verification.
    write(bytes + "x");
    CHECK(local(req, cached, root).empty());
    write(bytes.substr(0, bytes.size() - 1));
    CHECK(local(req, cached, root).empty());
    auto corrupted = bytes;
    corrupted[42] ^= 1;
    write(corrupted);
    CHECK(serve(req, "0", cached, root).empty());
    fs::remove(file);
#ifndef _WIN32
    fs::create_symlink(fs::absolute(root / name), file);
    CHECK(local(req, cached, root).empty());
    fs::remove(file);
    fs::remove_all(folder);
    fs::create_directory_symlink(fs::absolute(root), folder);
    CHECK(local(req, cached, root).empty());
#endif

    const auto fetch = [&](const std::string& reply) {
        return receive(req, [&](std::size_t offset) {
            CHECK(offset == 0);
            return reply;
        });
    };
    CHECK(fetch(encoded) == encoded);
    CHECK(fetch(neroshop::base64_encode(corrupted)).empty());
    CHECK(fetch("").empty());
    CHECK(fetch(encoded + "AAAA").empty());
    CHECK(fetch(std::string(encoded.size(), '?')).empty());
    CHECK(fetch(encoded.substr(0, encoded.size() - 3) + "h==").empty()); // Noncanonical pad bits
    CHECK(fetch(neroshop::base64_encode(bytes + "x")).empty());
    CHECK(fetch(neroshop::base64_encode(bytes.substr(0, 66))).empty());
    fs::remove_all(root);
    std::cout << "Image transfer boundaries passed\n";
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
