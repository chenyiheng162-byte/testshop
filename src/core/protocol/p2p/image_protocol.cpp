#include "image_protocol.hpp"

#include "../../crypto/sha3.hpp"
#include "../../../neroshop_config.hpp"

#include <algorithm>
#include <cstdint>
#include <string_view>

namespace neroshop::images {
namespace {

constexpr std::string_view magic = "NSI1";
constexpr std::size_t digest_size = 64;

bool valid_digest(const std::string& digest) {
    return digest.size() == digest_size &&
           digest.find_first_not_of("0123456789abcdef") == std::string::npos;
}

bool valid_size(std::size_t size) {
    return size > 0 && size <= NEROSHOP_MAX_IMAGE_SIZE;
}

std::size_t piece_length(std::size_t remaining) {
    return remaining < piece_size ? remaining : piece_size;
}

std::string hash(const unsigned char* data, std::size_t count) {
    return crypto::sha3_256(std::string(reinterpret_cast<const char*>(data), count));
}

} // namespace

bool valid_dimensions(int width, int height) {
    return width > 0 && height > 0 &&
        ((width <= 1600 && height <= 1600) ||
         (width <= 1920 && height <= 1280) ||
         (width <= 1280 && height <= 1920));
}

bool valid(const Manifest& m) {
    return valid_size(m.size) && valid_digest(m.digest) &&
           m.pieces.size() == (m.size + piece_size - 1) / piece_size &&
           std::all_of(m.pieces.begin(), m.pieces.end(), valid_digest) &&
           (m.pieces.size() != 1 || m.pieces.front() == m.digest);
}

Manifest describe(const Bytes& bytes) {
    if (!valid_size(bytes.size())) return {};
    Manifest m{hash(bytes.data(), bytes.size()), bytes.size(), {}};
    if (m.size <= piece_size) {
        m.pieces.push_back(m.digest);
    } else {
        for (std::size_t offset = 0; offset < m.size; offset += piece_size) {
            m.pieces.push_back(hash(bytes.data() + offset, piece_length(m.size - offset)));
        }
    }
    if (!valid(m)) return {};
    return m;
}

bool verify(const Manifest& m, const Bytes& bytes) {
    if (!valid(m) || m.size != bytes.size()) return false;
    const auto actual = describe(bytes);
    return m.digest == actual.digest && m.pieces == actual.pieces;
}

Bytes receive(const Manifest& m, Read read, Write write) {
    if (!valid(m)) return {};
    std::string request(magic);
    request += m.digest;
    if (!write(request.data(), request.size())) return {};

    unsigned char header[4];
    if (!read(header, sizeof header)) return {};
    std::uint32_t size = 0;
    for (auto byte : header) size = (size << 8) | byte;
    if (size != m.size) return {};

    Bytes bytes(m.size);
    std::size_t offset = 0;
    for (const auto& expected : m.pieces) {
        const auto count = piece_length(m.size - offset);
        auto* data = bytes.data() + offset;
        if (!read(data, count) || hash(data, count) != expected) return {};
        offset += count;
    }
    // valid() already requires equal digests for a single piece.
    if (m.size > piece_size && hash(bytes.data(), bytes.size()) != m.digest) return {};
    return bytes;
}

bool serve(Fetch fetch, Read read, Write write) {
    std::string request(magic.size() + digest_size, '\0');
    if (!read(request.data(), request.size()) || request.compare(0, magic.size(), magic) != 0)
        return false;
    const auto digest = request.substr(magic.size());
    if (!valid_digest(digest)) return false;

    const Bytes bytes = fetch(digest);
    const bool found = valid_size(bytes.size()) && hash(bytes.data(), bytes.size()) == digest;
    const auto size = found ? bytes.size() : 0;
    unsigned char header[4];
    for (std::size_t i = 0; i < 4; ++i)
        header[i] = static_cast<unsigned char>(size >> (24 - 8 * i));
    if (!write(header, sizeof header) || !found) return false;
    for (std::size_t offset = 0; offset < size; offset += piece_size) {
        if (!write(bytes.data() + offset, piece_length(size - offset))) return false;
    }
    return true;
}

} // namespace neroshop::images
