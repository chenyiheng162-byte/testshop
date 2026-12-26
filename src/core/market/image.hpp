#pragma once

#include <cstddef>
#include <vector>
#include <string>

namespace neroshop {

struct Image {
    std::string name;
    std::size_t size = 0;
    unsigned int id = 0; // The specific order in which images are displayed
    std::string source;
    std::vector<std::string> pieces;
    std::size_t piece_size = 0;
    std::vector<unsigned char> data;
    unsigned int width = 0;
    unsigned int height = 0;
    // Populated only after the GUI stores a publication for the STREAM service.
    std::string stream_host;
    std::string stream_sha3;
};

}
