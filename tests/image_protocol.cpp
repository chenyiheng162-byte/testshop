#include "core/protocol/p2p/image_protocol.hpp"

#include <cstring>
#include <iostream>
#include <stdexcept>
#include <utility>

namespace {
using namespace neroshop::images;

#define CHECK(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)

Read reader(const Bytes& input) {
    return [&input, offset = std::size_t{0}](void* data, std::size_t size) mutable {
        if (size > input.size() - offset) return false;
        std::memcpy(data, input.data() + offset, size);
        offset += size;
        return true;
    };
}

Write writer(Bytes& output) {
    return [&output](const void* data, std::size_t size) {
        const auto* p = static_cast<const unsigned char*>(data);
        output.insert(output.end(), p, p + size);
        return true;
    };
}

void limits() {
    CHECK(valid_dimensions(1600, 1600));
    CHECK(valid_dimensions(1920, 1280));
    CHECK(valid_dimensions(1280, 1920));
    CHECK(valid_dimensions(1, 1));
    CHECK(!valid_dimensions(0, 1600));
    CHECK(!valid_dimensions(100, -1));
    CHECK(!valid_dimensions(1600, 1601));
    CHECK(!valid_dimensions(1920, 1281));
    CHECK(!valid_dimensions(1281, 1920));
    CHECK(!valid_dimensions(1921, 1));
    CHECK(!valid(describe({})));
    CHECK(!valid(describe(Bytes(2097153))));

    const auto m = describe({'a', 'b', 'c'});
    CHECK(m.digest == "3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532");
    CHECK(m.pieces.size() == 1 && m.pieces.front() == m.digest);
    for (const Manifest& bad : std::vector<Manifest>{
        {"", 3, m.pieces}, {m.digest, 0, m.pieces}, {m.digest, 2097153, m.pieces},
        {m.digest, 3, {}}, {m.digest, 3, {m.digest, m.digest}},
        {m.digest, 3, {std::string(64, 'f')}},
        {m.digest, 3, {m.digest.substr(1)}}, {m.digest, 3, {std::string(64, 'A')}},
        {std::string(64, '/'), 3, m.pieces}, {m.digest, piece_size + 1, m.pieces}
    }) {
        CHECK(!valid(bad));
        CHECK(receive(bad, {}, {}).empty()); // Invalid metadata must not touch the stream.
    }
}

void round_trip(std::size_t size) {
    Bytes image(size);
    for (std::size_t i = 0; i < size; ++i) image[i] = i % 251;
    const auto m = describe(image);
    CHECK(m.size == image.size() && verify(m, image));
    CHECK(m.pieces.size() == (size + 524287) / 524288);
    Bytes query{'N','S','I','1'};
    query.insert(query.end(), m.digest.begin(), m.digest.end());
    Bytes reply;
    CHECK(serve([&](const std::string& key) {
        CHECK(key == m.digest);
        return image;
    }, reader(query), writer(reply)));
    CHECK(reply.size() == size + 4);
    CHECK(reply[0] == 0 && reply[1] == (size >> 16));
    CHECK(reply[2] == ((size >> 8) & 255) && reply[3] == (size & 255));
    Bytes sent;
    CHECK(receive(m, reader(reply), writer(sent)) == image);
    CHECK(sent == query);
}

void failures() {
    Bytes image(piece_size + 1, 0);
    image.back() = 255;
    const auto m = describe(image);
    const Write discard = [](const void*, std::size_t) { return true; };
    const Write disconnected = [](const void*, std::size_t) { return false; };
    CHECK(receive(m, {}, disconnected).empty());
    for (const Bytes& header : std::vector<Bytes>{{}, {0, 8}, {0, 0, 0, 0},
             {0, 8, 0, 2}, {0, 32, 0, 1}, {255, 255, 255, 255}}) {
        CHECK(receive(m, reader(header), discard).empty());
    }

    Bytes query{'N','S','I','1'};
    query.insert(query.end(), m.digest.begin(), m.digest.end());
    const Fetch fetch = [&](const std::string&) { return image; };
    Bytes reply;
    CHECK(serve(fetch, reader(query), writer(reply)));
    CHECK(!serve(fetch, reader(query), disconnected));
    CHECK(!serve(fetch, reader(query), [](const void*, std::size_t size) { return size == 4; }));
    auto wrong = m;
    wrong.digest = m.pieces[0];
    CHECK(receive(wrong, reader(reply), discard).empty());
    std::swap(wrong.pieces[0], wrong.pieces[1]);
    wrong.digest = m.digest;
    CHECK(!verify(wrong, image));
    CHECK(receive(wrong, reader(reply), discard).empty());
    reply[4] ^= 1;
    auto stream = reader(reply);
    std::size_t consumed = 0;
    CHECK(receive(m, [&](void* data, std::size_t size) {
        if (!stream(data, size)) return false;
        consumed += size;
        return true;
    }, discard).empty());
    CHECK(consumed == 4 + piece_size); // Rejected before reading the second piece.
    reply[4] ^= 1;
    reply.pop_back();
    CHECK(receive(m, reader(reply), discard).empty());
    image.back() ^= 1;
    CHECK(!verify(m, image));
    for (const std::size_t size : {image.size(), std::size_t{0}, std::size_t{2097153}}) {
        image.resize(size);
        Bytes miss;
        CHECK(!serve(fetch, reader(query), writer(miss)));
        CHECK(miss == Bytes(4, 0));
    }
    query[0] = 'X';
    CHECK(!serve({}, reader(query), discard));
    query[0] = 'N';
    query[4] = '/';
    CHECK(!serve({}, reader(query), discard));
    query.pop_back();
    CHECK(!serve({}, reader(query), discard));
}
}

int main() {
    limits();
    round_trip(1);
    round_trip(524288);
    round_trip(524289);
    round_trip(2097152);
    failures();
    std::cout << "Image protocol tests passed\n";
}
