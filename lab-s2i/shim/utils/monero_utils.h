#pragma once
// LAB ONLY: stands in for monero-cpp so node.cpp can be built without it. Signature checks always pass (the lab has no wallet).
#include <memory>
#include <string>
enum class monero_network_type { MAINNET, TESTNET, STAGENET };
namespace monero_utils { inline bool is_valid_address(const std::string&, monero_network_type) { return true; } }
namespace monero {
struct monero_wallet_config { std::string m_path, m_password; monero_network_type m_network_type; };
struct monero_message_signature_result { bool m_is_good; };
struct monero_wallet_full {
  static monero_wallet_full* create_wallet(const monero_wallet_config&, std::nullptr_t) { return new monero_wallet_full; }
  monero_message_signature_result verify_message(const std::string&, const std::string&, const std::string&) { return { true }; }
  void close(bool) {}
};
}
using namespace monero;
