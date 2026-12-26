#pragma once

// Only used by standalone tests. No wallet files, network or monero-cpp.
#define WALLET_HPP_NEROSHOP
#include <string>
#include <vector>

enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
namespace monero {
struct monero_subaddress {
    struct Address { std::string get() const; } m_address;
};
}
namespace neroshop {
class Wallet {
public:
    std::string sign_message(const std::string&, monero_message_signature_type) const { return "test"; }
    bool verify_message(const std::string&, const std::string&) const;
    std::string get_primary_address() const;
    bool is_valid_address(const std::string&) const;
    Wallet* get_monero_wallet() const;
    bool is_synced() const;
    void address_new();
    std::vector<monero::monero_subaddress> get_addresses_unused(int);
};
}
