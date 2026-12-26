// Small driver for manager.py. All executable and data paths are fixture paths.
#include "core/network/tor_manager.hpp"
#include "daemon/launcher.hpp"

#include <chrono>
#include <iostream>
#include <thread>

using namespace std::chrono_literals;

int main(int argc, char** argv) {
    if (argc != 4) return 2;
    const std::string mode = argv[1];
    if (mode == "launcher") {
        return neroshop::launcher_exited(argv[2]) && !neroshop::launcher_exited(argv[3]) &&
               !neroshop::launcher_exited(nullptr) && !neroshop::launcher_exited("-1") &&
               !neroshop::launcher_exited("999999999999999999999") &&
               !neroshop::launcher_exited("2other") ? 0 : 1;
    }
    const std::filesystem::path root = argv[2];
    neroshop::TorManager manager(static_cast<uint16_t>(std::stoi(argv[3])),
                                 root / "user", root / "bin" / "tor" / "tor");
    const auto start = std::chrono::steady_clock::now();
    if (mode == "cancel") {
        static const auto marker = root / "user" / "pid";
        try {
            manager.start_tor([] { return std::filesystem::exists(marker); });
            return 14;
        } catch (const std::runtime_error&) {
            return std::filesystem::exists(marker) &&
                   std::chrono::steady_clock::now() - start < 3s ? 0 : 15;
        }
    }
    if (mode == "daemon" || mode == "reuse") {
        manager.start_tor();
        const char* expected = mode == "reuse" ? "second.onion" : "fixture.onion";
        if (manager.get_onion_address() != expected) return 3;
    } else {
        manager.start_proxy();
        if (std::chrono::steady_clock::now() - start > 150ms) return 4;
    }
    auto await = [&](auto predicate) {
        while (!predicate()) {
            if (std::chrono::steady_clock::now() - start > 5s) return false;
            std::this_thread::sleep_for(10ms);
        }
        return true;
    };
    if (mode == "stall") {
        if (!await([&] { return manager.get_bootstrap_progress() == 10; })) return 5;
        if (manager.is_tor_ready()) return 6;
        const auto stop = std::chrono::steady_clock::now();
        manager.stop_tor();
        if (std::chrono::steady_clock::now() - stop > 1s) return 7;
    } else if (mode == "fail") {
        if (!await([&] { return manager.has_failed(); })) return 8;
    } else {
        if (mode == "retry") {
            if (!await([&] { return manager.has_failed(); })) return 9;
            manager.start_proxy();
        }
        if (!await([&] { return manager.is_tor_ready(); })) return 10;
        if (manager.is_tor_external() && manager.get_bootstrap_progress() != -1) return 13;
        std::cout << (manager.is_tor_external() ? "external " : "owned ")
                  << manager.get_socks_port() << std::endl;
        if (mode == "exit" && !await([&] { return manager.has_failed(); })) return 11;
        if (mode == "owned") return 0; // Destruction must also stop the child.
        manager.stop_tor();
    }
    return manager.is_tor_ready() ? 12 : 0;
}
