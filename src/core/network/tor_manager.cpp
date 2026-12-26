#include "tor_ports.hpp"
#include "tor_manager.hpp"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <utility>
#include <limits>
#include <vector>

#ifdef NEROSHOP_USE_QT
#include <QCoreApplication>
#endif
#ifndef _WIN32
#include <unistd.h>
#include <signal.h>
#endif

namespace neroshop {

namespace {
namespace fs = std::filesystem;
using namespace std::chrono_literals;

#ifdef _WIN32
constexpr auto executable = "tor.exe";
#else
constexpr auto executable = "tor";
#endif

fs::path bundled_executable() {
#ifdef NEROSHOP_USE_QT
    auto bin = fs::path(QCoreApplication::applicationDirPath().toStdString());
#elif defined(__linux__)
    std::error_code ec;
    auto bin = fs::read_symlink("/proc/self/exe", ec).parent_path();
#else
    fs::path bin;
#endif
    return bin.is_absolute() ? bin / "tor" / executable : fs::path{};
}

bool runnable(const fs::path& path) {
    std::error_code ec;
    if (!path.is_absolute() || !fs::is_regular_file(path, ec)) return false;
#ifndef _WIN32
    return access(path.c_str(), X_OK) == 0;
#else
    return true;
#endif
}

fs::path pid_file(const fs::path& data_dir, uint16_t port) {
    return data_dir / ("tor-" + std::to_string(port) + ".pid");
}

// Ignore stale PID files. Never terminate a process by a PID from disk.
bool has_live_pid(const fs::path& data_dir, uint16_t port) {
#ifndef _WIN32
    const auto path = pid_file(data_dir, port);
    std::error_code ec;
    if (!fs::is_regular_file(fs::symlink_status(path, ec)) || fs::file_size(path, ec) > 32) return false;
    std::ifstream file(path);
    long pid = 0;
    return (file >> pid) && (file >> std::ws).eof() &&
           pid > 0 && pid <= std::numeric_limits<pid_t>::max() &&
           ::kill(static_cast<pid_t>(pid), 0) == 0;
#else
    return false;
#endif
}

std::string owner_pid() {
#ifdef _WIN32
    return std::to_string(GetCurrentProcessId());
#else
    return std::to_string(getpid());
#endif
}

} // namespace

TorManager::TorManager(uint16_t port)
    : TorManager(port, get_default_tor_path(), bundled_executable()) {}

TorManager::TorManager(uint16_t port, fs::path directory, fs::path bundle)
    : directory(std::move(directory)), bundle(std::move(bundle)),
      hs_dir(this->directory / TOR_HIDDEN_SERVICE_DIR_FOLDER_NAME),
      data_dir(this->directory / "data"),
      torrc_path((this->directory / TOR_TORRC_FILENAME).string()),
      preferred_port(port), socks_port(port) {}

TorManager::~TorManager() {
    stop_tor();
}

void TorManager::create_torrc(const std::string& path, const std::string& hidden_service_dir,
                              uint16_t hidden_service_port) {
    if (fs::exists(path)) return; // Never delete existing settings when a port changes.
    add_hidden_service(hidden_service_dir, hidden_service_port);
    add_hidden_service((directory / "hidden_service_1").string(), hidden_service_port + 1);
}

void TorManager::add_hidden_service(const std::string& dir, uint16_t port) {
    const bool initialize = !fs::exists(torrc_path) || fs::file_size(torrc_path) == 0;
    std::ofstream file(torrc_path, std::ios::app);
    if (initialize) {
        file << "DataDirectory " << data_dir.string() << "\n"
             << "SocksPort 127.0.0.1:" << get_socks_port() << "\n"
             << "ControlPort auto\nCookieAuthentication 1\nLog notice stdout\n";
    }
    file << "\nHiddenServiceDir " << dir << "\n"
         << "HiddenServicePort " << port << " 127.0.0.1:" << port << "\n";
    file.close();
    if (!file) throw std::runtime_error("Failed to write torrc");
}

void TorManager::start_tor(bool (*cancelled)()) {
    if (is_running || external_tor || starter.joinable()) return;
    // An arbitrary system Tor can proxy HTTP but cannot supply the daemon's
    // inbound onion service. Preserve the existing second-node convention.
    if (has_live_pid(data_dir, preferred_port) && tor::is_tor(preferred_port)) {
        std::ifstream hostname(directory / "hidden_service_1" / "hostname");
        if (std::getline(hostname, onion_address) && !onion_address.empty()) {
            external_tor = true;
            return;
        }
    }
    launch(false);
    read_hostname(cancelled);
}

void TorManager::start_proxy() {
    if (has_failed()) stop_tor();
    if (starter.joinable() || is_running || external_tor) return;
    starter = std::thread([this] {
        try {
            try_proxy();
        } catch (const std::exception& e) {
            std::cerr << "[TorManager] " << e.what() << '\n';
            failed = true;
        }
    });
}

void TorManager::try_proxy() {
    std::vector<uint16_t> ports{preferred_port};
    if (preferred_port == 9050) {
        ports.push_back(9150); // Tor Browser
        ports.push_back(9052); // neroshopd
    }
    // The detached daemon is started alongside the GUI. Give its SOCKS
    // listener a chance to appear before starting a proxy-only child.
    for (int attempt = 0; attempt < 2; ++attempt) {
        if (attempt) {
            if (preferred_port != 9050) break;
            for (int i = 0; i < 10 && !stopping; ++i) std::this_thread::sleep_for(100ms);
        }
        // A daemon started with --socks-port or after a collision may be
        // elsewhere. Only consider its own per-port PID files, never scan TCP.
        std::error_code ec;
        for (const auto& entry : fs::directory_iterator(data_dir, ec)) {
            if (stopping || ports.size() >= 8) break;
            const auto name = entry.path().filename().string();
            if (name.size() < 9 || name.size() > 13 || name.compare(0, 4, "tor-") ||
                name.compare(name.size() - 4, 4, ".pid")) continue;
            uint16_t port = 0;
            const char* end = name.data() + name.size() - 4;
            const auto parsed = std::from_chars(name.data() + 4, end, port);
            if (parsed.ec == std::errc{} && parsed.ptr == end && port &&
                std::find(ports.begin(), ports.end(), port) == ports.end() &&
                has_live_pid(data_dir, port)) ports.push_back(port);
        }
        for (uint16_t port : ports) {
            if (stopping) return;
            if (!tor::is_tor(port)) continue;
            socks_port = port;
            external_tor = true;
            // An external proxy can disappear while the application is open.
            while (!stopping) {
                for (int i = 0; i < 100 && !stopping; ++i) std::this_thread::sleep_for(100ms);
                if (!stopping && !tor::is_tor(port)) {
                    failed = true;
                    return;
                }
            }
            return;
        }
    }
    if (stopping) return;
    launch(true);
    const auto deadline = std::chrono::steady_clock::now() + 90s;
    while (!stopping && !failed && !is_tor_ready()) {
        if (std::chrono::steady_clock::now() >= deadline)
            throw std::runtime_error("Tor bootstrap timed out");
        std::this_thread::sleep_for(100ms);
    }
}

void TorManager::launch(bool proxy_only) {
    fs::path program = directory / executable;
    if (!runnable(program)) program = bundle;
#ifndef _WIN32
    // Retain the standalone daemon's system installation fallback.
    if (!proxy_only && !runnable(program)) {
        program = "/usr/bin/tor";
        if (!runnable(program)) program = "/usr/local/bin/tor";
    }
#endif
    if (!runnable(program)) throw std::runtime_error("Tor executable unavailable");
    if (!directory.is_absolute()) throw std::runtime_error("Expected an absolute Tor directory");
    socks_port = tor::available_port(preferred_port);
    auto data = proxy_only ? directory / "proxy" : data_dir;
    fs::create_directories(data);
    auto config = proxy_only ? (data / TOR_TORRC_FILENAME).string() : torrc_path;
    if (proxy_only) {
        // An independent proxy must never lock the daemon's data directory
        // or enable onion services from the daemon's torrc.
        if (!fs::exists(config) && !std::ofstream(config))
            throw std::runtime_error("Failed to create Tor proxy configuration");
    } else {
        create_torrc(config, hs_dir.string(), TOR_HIDDEN_SERVICE_PORT);
    }

    // Override runtime settings on the command line. A stale SocksPort in a
    // user torrc must not select another listener or require rewriting it.
    std::vector<std::string> args{
        program.string(), "-f", config, "--RunAsDaemon", "0",
        "--SocksPort", "127.0.0.1:" + std::to_string(get_socks_port()),
        "--ControlPort", proxy_only ? "0" : "auto",
        "--Log", "notice stdout", "--__OwningControllerProcess", owner_pid()
    };
    if (proxy_only) {
        args.insert(args.end(), {"--DataDirectory", data.string()});
    } else {
        args.insert(args.end(), {"--CookieAuthentication", "1", "--PidFile",
                                 pid_file(data_dir, get_socks_port()).string()});
    }
    std::vector<const char*> command;
    for (const auto& arg : args) command.push_back(arg.c_str());
    command.push_back(nullptr);
    if (subprocess_create(command.data(), subprocess_option_no_window |
                          subprocess_option_combined_stdout_stderr, &tor_proc) != 0)
        throw std::runtime_error("Failed to start Tor process");

    is_running = true;
    progress_thread = std::thread([this] {
        FILE* pipe = subprocess_stdout(&tor_proc);
        char line[2048];
        while (pipe && fgets(line, sizeof(line), pipe)) {
            if (auto pos = std::strstr(line, "Bootstrapped ")) {
                int percent = 0, consumed = 0;
                std::sscanf(pos, "Bootstrapped %3d%%%n", &percent, &consumed);
                if (consumed && percent >= 0 && percent <= 100)
                    bootstrap_progress = percent;
            }
        }
        // The owner retains the process handle until stop_tor() reaps it.
        if (!stopping) failed = true;
    });
}

void TorManager::stop_tor() {
    stopping = true;
    if (starter.joinable()) starter.join();
    if (is_running) {
        // Only this instance's child may be signalled. subprocess_alive()
        // can reap an exited child and reset its PID to zero.
#ifndef _WIN32
        if (subprocess_alive(&tor_proc) == 1 && tor_proc.child > 0) {
            ::kill(tor_proc.child, SIGTERM);
            for (int i = 0; i < 10 && subprocess_alive(&tor_proc) == 1; ++i)
                std::this_thread::sleep_for(10ms);
        }
#endif
        if (subprocess_alive(&tor_proc) == 1) subprocess_terminate(&tor_proc);
        subprocess_join(&tor_proc, nullptr);
        if (progress_thread.joinable()) progress_thread.join();
        subprocess_destroy(&tor_proc);
        is_running = false;
    }
    onion_address.clear();
    bootstrap_progress = 0;
    external_tor = false;
    failed = false;
    stopping = false;
    socks_port = preferred_port;
}

void TorManager::read_hostname(bool (*cancelled)()) {
    const auto deadline = std::chrono::steady_clock::now() + 60s;
    while (!failed && std::chrono::steady_clock::now() < deadline) {
        if (cancelled && cancelled()) throw std::runtime_error("Tor startup cancelled");
        std::ifstream file(hs_dir / "hostname");
        if (std::getline(file, onion_address) && !onion_address.empty()) return;
        std::this_thread::sleep_for(100ms);
    }
    throw std::runtime_error("Tor did not provide an onion address");
}

void TorManager::set_socks_port(uint16_t port) {
    if (is_running || external_tor || starter.joinable()) return;
    preferred_port = port;
    socks_port = port;
}

uint16_t TorManager::get_socks_port() const {
    return socks_port;
}

int TorManager::get_bootstrap_progress() const {
    return external_tor ? -1 : bootstrap_progress.load();
}

std::string TorManager::get_onion_address() const {
    return onion_address;
}

bool TorManager::is_tor_running() const {
    return is_running && !failed;
}

bool TorManager::is_tor_ready() const {
    return !stopping && !failed && (external_tor || bootstrap_progress == 100);
}

bool TorManager::is_tor_external() const {
    return external_tor;
}

} // namespace neroshop
