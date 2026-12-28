// c++ -std=c++17 tests/daemon_path_test.cpp -o daemon_path_test
#include "../src/gui/daemon_path.hpp"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <unistd.h>

namespace fs = std::filesystem;

int main() {
    auto pattern = (fs::temp_directory_path() / "daemon-XXXXXX").string();
    if (!mkdtemp(pattern.data())) return 1;
    const fs::path root(pattern);
    const auto app = root / "app dir", bin = root / "bin", cwd = root / "other";
    for (const auto& dir : {app, bin, cwd}) fs::create_directory(dir);
    const auto previous = fs::current_path();
    fs::current_path(cwd);
    const auto path = (root / "missing").string() + ":" + bin.string();
    int failures = 0;
    auto check = [&](const fs::path& expected) {
        auto found = neroshop::find_daemon(app, path);
        bool ok = expected.empty() ? found.empty() : !found.empty() && fs::equivalent(found, expected);
        if (!ok) ++failures;
        std::cout << (ok ? "ok    " : "FAIL  ") << "expected " << expected << ", found " << found << "\n";
    };
    auto executable = [](const fs::path& file) {
        std::ofstream(file) << "#!/bin/sh\nexit 0\n";
        fs::permissions(file, fs::perms::owner_all);
    };
    check({});
    fs::create_directory(app / "neroshopd.AppImage");
    std::ofstream(app / "neroshopd").close();
    check({});
    executable(bin / "neroshopd");
    check(bin / "neroshopd");
    executable(cwd / "neroshopd.AppImage");
    check(bin / "neroshopd");
    executable(app / "neroshopd");
    check(app / "neroshopd");
    fs::remove(app / "neroshopd.AppImage");
    executable(app / "neroshopd.AppImage");
    check(app / "neroshopd.AppImage");
    fs::remove_all(app);
    fs::remove_all(bin);
    check(cwd / "neroshopd.AppImage");
    fs::remove(cwd / "neroshopd.AppImage");
    executable(cwd / "neroshopd");
    check(cwd / "neroshopd");
    fs::current_path(previous);
    fs::remove_all(root);
    return failures ? 1 : 0;
}
