#pragma once

#ifndef TOR_MANAGER_HPP_NEROSHOP
#define TOR_MANAGER_HPP_NEROSHOP

#include <cstdint> // uint16_t
#include <filesystem>
#include <iostream>
#include <string>
#include <atomic>
#include <thread>
#include <cstdlib>

#include <subprocess.h>

#include "../../neroshop_config.hpp" // get_default_config_path(), NEROSHOP_P2P_DEFAULT_PORT

inline const std::filesystem::path TOR_HIDDEN_SERVICE_DIR_FOLDER_NAME{"hidden_service"};
inline constexpr uint16_t TOR_HIDDEN_SERVICE_PORT = NEROSHOP_P2P_DEFAULT_PORT;
inline const std::filesystem::path TOR_TORRC_FILENAME{"torrc"}; // Will be stored in get_default_config_path() + "/tor"

namespace neroshop {

inline std::filesystem::path get_default_tor_path() {
#if defined(__linux__) && !defined(NEROSHOP_USE_QT)
    // Match the GUI's QStandardPaths, including nonstandard home directories.
    if (auto dir = std::getenv("XDG_CONFIG_HOME"); dir && *dir == '/')
        return std::filesystem::path(dir) / "neroshop" / "tor";
    if (auto home = std::getenv("HOME"); home && *home == '/')
        return std::filesystem::path(home) / ".config" / "neroshop" / "tor";
#endif
    return std::filesystem::path(get_default_config_path()) / "tor";
}

inline std::filesystem::path get_hidden_service_dir_path(unsigned int id = 0) {
    auto base = get_default_tor_path();
    if(id > 0) {
        return base / (TOR_HIDDEN_SERVICE_DIR_FOLDER_NAME.string() + "_" + std::to_string(id));
        // "hidden_service_1", "hidden_service_2", "hidden_service_3", etc.
    }
    return base / TOR_HIDDEN_SERVICE_DIR_FOLDER_NAME;
}

class TorManager {
public:
    explicit TorManager(uint16_t socks_port = 9050);
    TorManager(uint16_t socks_port, std::filesystem::path directory, std::filesystem::path bundle);
    ~TorManager();
    
    // A detached daemon can lose its launching GUI while it waits for an onion address.
    void start_tor(bool (*cancelled)() = nullptr);
    void start_proxy(); // GUI. Starts discovery and bootstrap in the background.
    bool has_failed() const { return failed.load(); }
    void stop_tor();
    void add_hidden_service(const std::string& hidden_service_dir, uint16_t hidden_service_port);
    
    void set_socks_port(uint16_t socks_port); // Call BEFORE start_tor()
    
    uint16_t get_socks_port() const;
    int get_bootstrap_progress() const; // -1 for externally managed proxies
    std::string get_onion_address() const;
    
    bool is_tor_running() const;
    bool is_tor_ready() const; // Local bootstrap complete or external SOCKS listener available
    bool is_tor_external() const;
private:
    void create_torrc(const std::string& torrc_path, const std::string& hidden_service_dir, uint16_t hidden_service_port);
    void read_hostname(bool (*cancelled)());
    void launch(bool proxy_only);
    void try_proxy();

    const std::filesystem::path directory;
    const std::filesystem::path bundle;
    const std::filesystem::path hs_dir;
    const std::filesystem::path data_dir;
    const std::string torrc_path;
    std::string onion_address;
    uint16_t preferred_port;
    std::atomic<uint16_t> socks_port;
    std::atomic<int> bootstrap_progress{0};
    std::atomic<bool> is_running{false};
    std::atomic<bool> external_tor{false};
    std::atomic<bool> stopping{false};
    std::atomic<bool> failed{false};
    std::thread starter;
    std::thread progress_thread;
    struct subprocess_s tor_proc{};
};

}

#endif
