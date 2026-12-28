#pragma once

#include <filesystem>
#include <sstream>
#include <string>
#ifndef _WIN32
#include <unistd.h>
#endif

namespace neroshop {

inline std::filesystem::path find_daemon(const std::filesystem::path& app_dir, const std::string& path) {
    namespace fs = std::filesystem;
#ifdef _WIN32
    constexpr char separator = ';';
    const char* names[] = {"neroshopd.exe"};
#else
    constexpr char separator = ':';
    const char* names[] = {"neroshopd.AppImage", "neroshopd"};
#endif
    auto find_in = [&](const fs::path& dir) -> fs::path {
        if (dir.empty()) return {};
        for (auto name : names) {
            std::error_code error;
            auto file = fs::absolute(dir / name, error);
            if (error || !fs::is_regular_file(file, error)) continue;
#ifndef _WIN32
            if (::access(file.c_str(), X_OK) != 0) continue;
#endif
            return file;
        }
        return {};
    };
    auto file = find_in(app_dir);
    if (!file.empty()) return file;

    std::istringstream paths(path);
    std::string dir;
    while (std::getline(paths, dir, separator)) {
        file = find_in(fs::u8path(dir));
        if (!file.empty()) return file;
    }
    return find_in(".");
}

}
