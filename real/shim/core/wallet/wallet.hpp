#pragma once
// Test stand-in for neroshop::Wallet around a REAL monero_wallet_full (regtest, throw-away wallet).
// daemon_connect_remote() is the one of src/core/wallet/wallet.cpp without the printing.
#include <atomic>
#include <future>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
#include <wallet/monero_wallet_full.h>
constexpr double PICONERO = 0.000000000001;
using namespace monero;
namespace neroshop {
enum class WalletType { Monero = 0, Wownero };
enum class WalletError { Ok = 0, WrongPassword };
class Wallet {
public:
    Wallet(WalletType) {}
    std::unique_ptr<monero::monero_wallet_full> monero_wallet_obj;
    std::mutex wallet_data_mutex; double percentage = 0; unsigned int height = 0, start_height = 0, end_height = 0; std::string message;
    std::atomic<bool> first_sync_done{false};
    int create_random(const std::string&, const std::string&, const std::string&) { return 1; }
    int restore_from_seed(const std::string& seed, unsigned int) {
        monero::monero_wallet_config config;
        config.m_password = std::string("throwaway"); config.m_seed = seed; config.m_restore_height = 0;
        config.m_network_type = monero::monero_network_type::MAINNET; config.m_regtest = true;
        monero_wallet_obj.reset(monero::monero_wallet_full::create_wallet(config));
        return 0;
    }
    int restore_from_keys(const std::string&, const std::string&, const std::string&) { return 1; }
    int open(const std::string&, const std::string&) { return 1; }
    void close(bool) {}
    monero::monero_wallet_full* get_monero_wallet() const { return monero_wallet_obj.get(); }
    bool is_opened() const { return !!monero_wallet_obj; }
    bool is_synced() const { return monero_wallet_obj && monero_wallet_obj->is_synced(); }
    bool is_connected_to_daemon() const { return monero_wallet_obj && monero_wallet_obj->is_connected_to_daemon(); }
    bool is_daemon_synced() const { return monero_wallet_obj && monero_wallet_obj->is_daemon_synced(); }
    bool verify_password(const std::string&) const { return true; }
    monero::monero_subaddress create_subaddress(unsigned int, const std::string&) const { return {}; }
    void transfer(const std::string&, double) {}
    void transfer(const std::vector<std::pair<std::string, double>>&) {}
    std::string sign_message(const std::string&, monero_message_signature_type) const { return ""; }
    bool verify_message(const std::string&, const std::string&) const { return true; }
    std::string make_uri(const std::string&, double, const std::string&, const std::string&) const { return ""; }
    static bool parse_uri(const std::string&, std::string&, double&, std::string&, std::string&) { return true; }
    WalletType get_wallet_type() const { return WalletType::Monero; }
    int get_wallet_network_type() const { return 0; }
    std::string get_wallet_network_type_as_string() const { return ""; }
    std::string get_network_port() const { return ""; }
    std::string get_seed() const { return ""; }
    std::string get_seed_language() const { return ""; }
    std::vector<std::string> get_seed_languages() const { return {}; }
    std::string get_primary_address() const { return ""; }
    std::vector<monero::monero_subaddress> get_addresses_all(unsigned int) { return {}; }
    std::vector<monero::monero_subaddress> get_addresses_used(unsigned int) { return {}; }
    std::vector<monero::monero_subaddress> get_addresses_unused(unsigned int) { return {}; }
    double get_balance() const { return 0; } double get_balance(unsigned int) const { return 0; } double get_balance(unsigned int, unsigned int) const { return 0; }
    double get_unlocked_balance() const { return 0; } double get_unlocked_balance(unsigned int) const { return 0; } double get_unlocked_balance(unsigned int, unsigned int) const { return 0; }
    void daemon_connect_remote(const std::string& ip, const std::string& port, const std::string&, const std::string&, const monero_wallet_listener* listener) {
        monero_wallet_obj->set_daemon_connection(std::make_shared<monero::monero_rpc_connection>("http://" + ip + ":" + port));
        if(!monero_wallet_obj->is_connected_to_daemon()) throw std::runtime_error("no daemon");
        std::thread([this, listener]() {
            monero_wallet_obj->sync(0, *const_cast<monero_wallet_listener*>(listener));
            first_sync_done = true;
            monero_wallet_obj->start_syncing(5000);
            if(monero_wallet_obj->is_daemon_synced()) monero_wallet_obj->add_listener(*const_cast<monero_wallet_listener*>(listener));
        }).detach();
    }
    bool daemon_connect_local(const std::string&, const std::string&) { return true; }
    void daemon_open(const std::string&, bool, bool, const std::string&, unsigned int) {}
    void set_wallet_type(WalletType) {}
    void set_network_type_by_string(const std::string&) {}
    bool file_exists(const std::string&) const { return false; }
    bool is_valid_address(const std::string&) const { return true; }
    bool is_valid_openalias_address(const std::string&) const { return false; }
};
}
