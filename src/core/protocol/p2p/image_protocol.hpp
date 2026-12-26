#pragma once

#include <cstddef>
#include <functional>
#include <string>
#include <vector>

namespace neroshop::images {

using Bytes = std::vector<unsigned char>;
inline constexpr std::size_t piece_size = 512 * 1024;

struct Manifest {
    std::string digest;
    std::size_t size = 0;
    std::vector<std::string> pieces;
};

bool valid_dimensions(int width, int height);
bool valid(const Manifest& manifest);
Manifest describe(const Bytes& bytes);
bool verify(const Manifest& manifest, const Bytes& bytes);

// Read and Write must transfer exactly the requested byte count or fail.
// Fetch looks up one local publication by digest, returning {} on a miss.
using Read = std::function<bool(void*, std::size_t)>;
using Write = std::function<bool(const void*, std::size_t)>;
using Fetch = std::function<Bytes(const std::string&)>;

// Use a fresh stream per call. On failure return {} or false, or propagate
// the callback's exception. The caller must check dimensions before decoding.
Bytes receive(const Manifest& manifest, Read read, Write write);
bool serve(Fetch fetch, Read read, Write write);

} // namespace neroshop::images
