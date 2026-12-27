#pragma once

// A lookup table for testing argument forwarding and wallet lifetime without Monero.
#include <map>
namespace monero {
namespace monero_network_type {
inline int STAGENET = 1; // Mutable only here, to simulate a network change.
constexpr int MAINNET = 2;
}
namespace monero_utils {
inline bool is_valid_address(const std::string& address, int network) {
    if (address == "throw") throw 1;
    return network == 1 ? address == "alice" || address == "bob" : address == "main";
}
}
struct monero_wallet_config {
    std::string m_path, m_password;
    int m_network_type;
};
inline std::map<std::string, std::pair<std::string, std::string>> signed_data;
inline std::string sign(const std::string& text, const std::string& address, std::string prefix = "SigV2") {
    auto sig = prefix + std::string(88, 'a' + signed_data.size());
    signed_data[sig] = {text, address};
    return sig;
}
inline std::atomic<int> active{0}, overlaps{0}, calls{0}, closed{0};
inline bool fail_create = false, return_null = false, fail_verify = false;
struct monero_wallet_full {
    int network;
    static monero_wallet_full* create_wallet(monero_wallet_config& config, std::nullptr_t) {
        if (fail_create) throw 1;
        if (return_null) return nullptr;
        return new monero_wallet_full{config.m_network_type};
    }
    int get_network_type() const { return network; }
    void close(bool) { ++closed; }
    struct Result { bool m_is_good; };
    Result verify_message(const std::string& text, const std::string& address, const std::string& sig) {
        ++calls;
        if (fail_verify) throw 1;
        if (++active > 1) ++overlaps;
        std::this_thread::yield();
        const auto& data = signed_data;
        auto it = data.find(sig);
        bool good = it != data.end() && it->second == std::make_pair(text, address)
            && monero_utils::is_valid_address(address, network);
        --active;
        return {good};
    }
};
}
