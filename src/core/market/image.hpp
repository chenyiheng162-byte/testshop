#pragma once

#include <iostream>
#include <string>
#include <vector>

#include "../crypto/sha3.hpp"

namespace neroshop {

// Preserve the old hash and suffix for existing names. A dot in the
// directory is never part of the suffix.
inline std::string image_cache_name(const std::string& path) {
    const auto name = path.substr(path.find_last_of("\\/") + 1);
    const auto dot = name.find_last_of('.');
    if(dot == std::string::npos || dot == 0 || dot + 1 == name.size()) return crypto::sha3_256(name);
    return crypto::sha3_256(name.substr(0, dot)) + name.substr(dot);
}

struct Image {
    std::string name;
    size_t size;
    unsigned int id = 0; // The specific order in which images are displayed
    std::string source;
    std::vector<std::string> pieces;
    size_t piece_size;
    std::vector<unsigned char> data;
    unsigned int width = 0;
    unsigned int height = 0;
};

}
