#pragma once

#include "../core/protocol/p2p/node.hpp"
#include "../core/tools/string.hpp"
#include "../core/version.hpp"

#include <cxxopts.hpp>
#include <cstdint>
#include <optional>
#include <ostream>
#include <stdexcept>

namespace neroshop {

struct DaemonArguments {
    NetworkType network_type = NetworkType::Tor;
    uint16_t socks_port = 9052;
    cxxopts::ParseResult result;
};

// Return an exit code for help, version or invalid arguments. Otherwise continue startup.
inline std::optional<int> parse_daemon_arguments(int argc, const char* const* argv, DaemonArguments& args,
                                                 std::ostream& out, std::ostream& err) {
    try {
        cxxopts::Options options("neroshopd", "neroshopd v" NEROSHOP_DAEMON_VERSION);
        options.add_options()
            ("h,help", "Print usage")
            ("v,version", "Show version")
            ("rpc,enable-rpc", "Enables the RPC daemon server")
            ("public,public-node", "Make this node publicly accessible")
            ("network,network-type", "Set anonymous overlay network [i2p | tor]", cxxopts::value<std::string>())
            ("socks-port", "Set Tor SocksPort (1-65534)", cxxopts::value<unsigned int>())
            ("tor,enable-tor", "Start Tor even when using I2P");

        args = DaemonArguments{};
        args.result = options.parse(argc, argv);
        const auto& result = args.result;
        if (!result.unmatched().empty()) {
            throw std::invalid_argument("Unexpected argument: " + result.unmatched().front());
        }
        if (result.count("help")) {
            out << options.help() << "\n";
            return 0;
        }
        if (result.count("version")) {
            out << "neroshopd version " << NEROSHOP_DAEMON_VERSION << "\n";
            return 0;
        }

        if (result.count("network") > 1 || result.count("socks-port") > 1) {
            throw std::invalid_argument("Specify --network and --socks-port at most once each");
        }
        if (result.count("network")) {
            const auto network = string_tools::lower(result["network"].as<std::string>());
            if (network == "reticulum") throw std::invalid_argument("Reticulum is not supported yet");
            if (network == "i2p") args.network_type = NetworkType::I2P;
            else if (network != "tor") throw std::invalid_argument("Expected --network tor or --network i2p");
            out << "\033[1;90mSelected overlay network: " << network << "\033[0m\n";
        }

        if (result.count("socks-port")) {
            if (args.network_type != NetworkType::Tor && !result["tor"].as<bool>()) {
                throw std::invalid_argument("--socks-port requires --network tor or --tor");
            }
            const auto port = result["socks-port"].as<unsigned int>();
            // TorManager uses the next port for ControlPort.
            if (port == 0 || port > 65534) throw std::invalid_argument("--socks-port must be between 1 and 65534");
            args.socks_port = static_cast<uint16_t>(port);
        }
        return std::nullopt;
    } catch (const std::exception& e) {
        err << "neroshopd: " << e.what() << "\nTry 'neroshopd --help' for usage.\n";
        return 1;
    }
}

}
