#pragma once
// Fake neroshop::Wallet and monero types: only what wallet_manager.cpp names. NOT the real wallet.
#include <atomic>
#include <chrono>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>
#include "rapidjson/document.h"
constexpr double PICONERO = 0.000000000001;
template <class T> struct Opt { T v{}; const T& get() const { return v; } };
struct monero_output_wallet;
struct monero_wallet_listener { virtual ~monero_wallet_listener() {} };
enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
struct monero_transfer_query {};
struct monero_tx_wallet {
    virtual ~monero_tx_wallet() {} // polymorphic, for dynamic_pointer_cast
    std::string hash; int fee = 0; Opt<bool> m_is_confirmed, m_is_locked;
    rapidjson::Value to_rapidjson_val(rapidjson::Allocator&) const { rapidjson::Value v; v.strings["hash"] = hash; v.ints["fee"] = fee; return v; }
};
struct monero_transfer {
    Opt<unsigned long long> m_amount; Opt<unsigned int> m_account_index; std::shared_ptr<monero_tx_wallet> m_tx; bool in = true;
    Opt<bool> is_incoming() const { return {in}; } Opt<bool> is_outgoing() const { return {!in}; }
};
struct monero_output_wallet { Opt<unsigned long long> m_amount; std::shared_ptr<monero_tx_wallet> m_tx; Opt<unsigned int> m_account_index, m_subaddress_index; };
struct monero_tx_wallet_full_flags {};
namespace monero {
struct monero_subaddress { Opt<unsigned int> m_account_index, m_index; Opt<std::string> m_address, m_label; Opt<unsigned long long> m_balance, m_unlocked_balance, m_num_unspent_outputs, m_num_blocks_to_unlock; Opt<bool> m_is_used; };
struct monero_wallet_full {
    static inline std::atomic<int> reads{0}, readers{0}, destroyed_while_reading{0};
    static inline std::atomic<int> delay_ms{0};
    static inline std::atomic<bool> fail{false};
    std::mutex sync_mutex; // like m_sync_mutex of the real one
    std::string name; int count = 0;
    std::vector<std::shared_ptr<monero_transfer>> get_transfers(const monero_transfer_query&) {
        ++reads; ++readers;
        std::this_thread::sleep_for(std::chrono::milliseconds(delay_ms.load()));
        std::vector<std::shared_ptr<monero_transfer>> list;
        { std::lock_guard<std::mutex> lock(sync_mutex);
          for (int i = 0; i < count; ++i) { auto t = std::make_shared<monero_transfer>(); t->m_amount.v = 1000 + i; t->in = i % 2 == 0; t->m_tx = std::make_shared<monero_tx_wallet>(); t->m_tx->hash = name + std::to_string(i); t->m_tx->fee = 5; list.push_back(t); } }
        --readers;
        if (fail) throw std::runtime_error("fake read error");
        return list;
    }
    void add(int n) { std::lock_guard<std::mutex> lock(sync_mutex); count += n; }
    ~monero_wallet_full() { if (readers) ++destroyed_while_reading; name.assign(64, 'x'); count = -1; }
};
}
namespace neroshop {
enum class WalletType { Monero = 0, Wownero };
enum class WalletError { Ok = 0, WrongPassword };
class Wallet {
public:
    Wallet(WalletType) {}
    static inline int next_count = 3; // transfers of the next wallet that gets opened
    std::unique_ptr<monero::monero_wallet_full> monero_wallet_obj;
    std::mutex wallet_data_mutex; double percentage = 0; unsigned int height = 0, start_height = 0, end_height = 0; std::string message;
    int make(const std::string& n) { monero_wallet_obj = std::make_unique<monero::monero_wallet_full>(); monero_wallet_obj->name = n; monero_wallet_obj->count = next_count; return 0; }
    int create_random(const std::string&, const std::string&, const std::string& p) { return make(p); }
    int restore_from_seed(const std::string& s, unsigned int) { return make(s); }
    int restore_from_keys(const std::string& a, const std::string&, const std::string&) { return make(a); }
    int open(const std::string& p, const std::string& pw) { if (pw == "wrong") return 1; return make(p); }
    void close(bool) { if (!monero_wallet_obj) throw std::runtime_error("not opened"); }
    monero::monero_wallet_full* get_monero_wallet() const { return monero_wallet_obj.get(); }
    bool is_opened() const { return !!monero_wallet_obj; }
    bool is_synced() const { return true; }
    bool is_connected_to_daemon() const { return true; }
    bool is_daemon_synced() const { return true; }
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
    void daemon_connect_remote(const std::string&, const std::string&, const std::string&, const std::string&, const monero_wallet_listener*) {}
    bool daemon_connect_local(const std::string&, const std::string&) { return true; }
    void daemon_open(const std::string&, bool, bool, const std::string&, unsigned int) {}
    void set_wallet_type(WalletType) {}
    void set_network_type_by_string(const std::string&) {}
    bool file_exists(const std::string&) const { return false; }
    bool is_valid_address(const std::string&) const { return true; }
    bool is_valid_openalias_address(const std::string&) const { return false; }
};
}
