// c++ -std=c++17 -Iexternal/cxxopts/include tests/daemon_args_test.cpp -o daemon_args_test
// Stop at argument parsing, before the daemon touches its database or starts Tor.
#include "../src/daemon/arguments.hpp"

#include <iostream>
#include <sstream>
#include <vector>

int main() {
    int failures = 0;
    auto check = [&](std::initializer_list<const char*> flags, int expected, const std::string& message = "",
                     int port = 9052, bool i2p = false, bool start_tor = true) {
        std::vector<const char*> argv{"neroshopd"};
        argv.insert(argv.end(), flags);
        argv.push_back(nullptr);
        neroshop::DaemonArguments args;
        std::ostringstream out, err;
        bool ok = false;
        try {
            auto code = neroshop::parse_daemon_arguments(argv.size() - 1, argv.data(), args, out, err);
            ok = code.value_or(-1) == expected;
            if (expected == -1) {
                ok = ok && args.socks_port == port && (!i2p || args.result.count("tor")) == start_tor
                    && (args.network_type == neroshop::NetworkType::I2P) == i2p;
            } else if (expected == 0) {
                ok = ok && err.str().empty() && out.str().find(message) != std::string::npos
                    && out.str().find("reticulum") == std::string::npos;
            } else {
                ok = ok && !err.str().empty() && err.str().find(message) != std::string::npos;
            }
        } catch (const std::exception& e) {
            err << e.what();
        }
        std::cout << (ok ? "ok    " : "FAIL  ") << "neroshopd";
        for (auto arg : flags) std::cout << " " << arg;
        if (!ok) {
            ++failures;
            std::cout << " (" << err.str() << ")";
        }
        std::cout << "\n";
    };
    check({}, -1);
    check({"--help"}, 0, "--network");
    check({"-v"}, 0, "version");
    check({"--network=TOR", "--socks-port", "1"}, -1, "", 1);
    check({"--socks-port=65534"}, -1, "", 65534);
    check({"--network", "i2p"}, -1, "", 9052, true, false);
    check({"--network=i2p", "--tor", "--socks-port=9150"}, -1, "", 9150, true);
    check({"--network-type=I2P", "--enable-tor", "--socks-port", "9151"}, -1, "", 9151, true);
    check({"--net", "tor"}, 1);
    check({"seed1"}, 1);
    check({"--", "seed1"}, 1);
    check({"--network"}, 1);
    check({"--network=bad"}, 1);
    check({"--network=mainnet"}, 1, "Expected --network");
    check({"--network-type=stagenet"}, 1, "Expected --network");
    check({"--mainnet"}, 1);
    check({"--network=Reticulum"}, 1, "not supported");
    check({"--network=i2p", "--socks-port=9052"}, 1, "--tor");
    check({"--network=i2p", "--tor=false", "--socks-port=9052"}, 1);
    check({"--network=bad", "--network=tor"}, 1);
    check({"--socks-port=70000", "--socks-port=80"}, 1);
    check({"--socks-port"}, 1);
    for (auto value : {"", "-1", "0", "65535", "70000", "4294967296", "99999999999999999999999", "abc", "80abc"})
        check({"--socks-port", value}, 1);
    return failures ? 1 : 0;
}
