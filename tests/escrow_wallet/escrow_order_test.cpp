// Whole escrow orders with real Monero wallets on a private regtest chain: three complete clients
// (see ../escrow/lab.hpp), whose identities, signatures, escrow wallets and payouts are all real.
// SIMULATED: only the DHT, and the time between two steps.
//
//   escrow_order_test <scenario> <daemon rpc uri> <empty work directory>
//
// The daemon has to be "monerod --regtest --offline", see run.sh. All wallets are throw-away wallets.

#include "../escrow/lab.hpp"
#include "core/wallet/monero/multisig_wallet.hpp"
#include "core/wallet/monero/signature.hpp"

#include <daemon/monero_daemon_rpc.h>

#include <filesystem>
#include <fstream>

namespace fs = std::filesystem;
using namespace lab;

namespace {

constexpr auto NETWORK = monero::monero_network_type::MAINNET; // regtest uses mainnet address prefixes
constexpr uint64_t AMOUNT = 1234567890123ULL;
constexpr uint64_t FEE = AMOUNT / 200;
constexpr uint64_t MAX_NETWORK_FEE = 5000000000ULL;

void check(bool ok, const std::string& what) {
    if(!ok) throw std::runtime_error("CHECK FAILED: " + what);
    std::cout << "  ok: " << what << std::endl;
}

using MainWallet = std::unique_ptr<monero::monero_wallet_full>;

struct Chain {
    std::string uri;
    fs::path dir;
    monero::monero_daemon_rpc daemon;
    MainWallet miner;
    std::ofstream secrets; // run.sh looks for these in the output

    Chain(const std::string& uri, const fs::path& dir) : uri(uri), dir(dir), daemon(uri), secrets(dir / "secrets.txt") {
        miner = wallet();
        mine(130);
        miner->set_daemon_connection(std::make_shared<monero::monero_rpc_connection>(uri)); // forgets the height it asked for at the start
        sync(*miner);
    }
    MainWallet wallet() {
        monero::monero_wallet_config config;
        config.m_path = std::string();
        config.m_password = std::string("ordinary");
        config.m_network_type = NETWORK;
        config.m_regtest = true;
        config.m_server = std::make_shared<monero::monero_rpc_connection>(uri);
        MainWallet wallet(monero::monero_wallet_full::create_wallet(config));
        secrets << wallet->get_primary_address() << "\n" << wallet->get_seed() << std::endl;
        return wallet;
    }
    void mine(uint64_t blocks) { while(blocks--) daemon.generate_blocks(miner->get_primary_address(), 1); }
    void sync(monero::monero_wallet_full& wallet) {
        const uint64_t height = daemon.get_height();
        for(int i = 0; i < 3 && wallet.get_height() < height; ++i) wallet.sync();
        if(wallet.get_height() < height) throw std::runtime_error("an ordinary wallet does not sync");
    }
    void pay(const std::string& address, uint64_t amount) {
        secrets << address << std::endl;
        sync(*miner);
        monero::monero_tx_config config;
        config.m_account_index = 0;
        config.m_address = address;
        config.m_amount = amount;
        config.m_relay = true;
        miner->create_tx(config);
    }
};

// As in src/gui/escrow_dht.cpp: the user id is the wallet's address and its key signs
class WalletIdentity : public EscrowIdentity {
public:
    monero::monero_wallet_full& wallet; std::string role;
    WalletIdentity(monero::monero_wallet_full& wallet, const std::string& role) : wallet(wallet), role(role) {}
    std::string id() const override { return wallet.get_primary_address(); }
    std::string sign(const std::string& text) override { return wallet.sign_message(text, monero::monero_message_signature_type::SIGN_WITH_SPEND_KEY, 0, 0); }
    bool verify(const std::string& text, const std::string& address, const std::string& signature) override {
        return is_spend_key_signature(wallet.verify_message(text, address, signature));
    }
    std::string public_key() const override { return keys_of(role).first; }
    std::string private_key() const override { return keys_of(role).second; }
    std::string payout_address() override { return wallet.get_address(0, 1); } // a subaddress, as wallets do
};

struct Scenario { const char * name; EscrowMode mode; Goal goal; bool restarts; };
const std::vector<Scenario> SCENARIOS {
    { "order_2of2_release", EscrowMode::TwoOfTwo, Goal::Release, false },
    { "order_2of2_refund", EscrowMode::TwoOfTwo, Goal::Refund, false },
    { "order_2of3_release", EscrowMode::TwoOfThree, Goal::Release, true },
    { "order_2of3_refund", EscrowMode::TwoOfThree, Goal::Refund, false },
    { "order_ruling_buyer", EscrowMode::TwoOfThree, Goal::RuleForBuyer, false },
    { "order_ruling_seller", EscrowMode::TwoOfThree, Goal::RuleForSeller, true },
};

void play(const Scenario& scenario, Chain& chain) {
    std::vector<MainWallet> wallets;
    for(int i = 0; i < 3; ++i) { wallets.push_back(chain.wallet()); chain.secrets << wallets[i]->get_address(0, 1) << std::endl; }
    const EscrowArbiter market { wallets[2]->get_primary_address(), wallets[2]->get_address(0, 1), 50 };
    Dht dht;
    std::vector<std::unique_ptr<Party>> parties;
    const std::vector<std::string> names { "buyer", "seller", "arbiter" };
    for(int i = 0; i < 3; ++i) {
        parties.push_back(std::make_unique<Party>(dht, std::make_unique<WalletIdentity>(*wallets[i], names[i]), (chain.dir / (names[i] + ".sqlite3")).string(),
            default_escrow_session_factory(*wallets[i], (chain.dir / names[i]).string(), true), market));
    }
    EscrowIdentity& buyer = *parties[0]->identity, & seller = *parties[1]->identity;
    check(seller.verify("text", buyer.id(), buyer.sign("text")), "a signature of the spend key counts");
    const std::string view = wallets[0]->sign_message("text", monero::monero_message_signature_type::SIGN_WITH_VIEW_KEY, 0, 0);
    check(wallets[1]->verify_message("text", buyer.id(), view).m_is_good && !seller.verify("text", buyer.id(), view), "one of the view key does not");
    Order order { "order-1", scenario.mode, scenario.goal, AMOUNT };
    order.deposit = [&](const std::string& address, uint64_t amount) {
        chain.pay(address, amount);
        chain.mine(11);
    };
    order.after_round = [&] {
        chain.mine(2);
        if(scenario.restarts) for(auto& party : parties) party->restart(); // everybody closes neroshop after every round
    };
    const std::string problem = run(order, *parties[0], *parties[1], *parties[2]);
    check(problem.empty(), problem.empty() ? "the order is finished after " + std::to_string(order.rounds) + " rounds" : problem);
    check(!order.address.empty(), "all parties showed the same address before the buyer paid");

    std::vector<uint64_t> got;
    for(auto& wallet : wallets) { chain.sync(*wallet); got.push_back(wallet->get_balance()); }
    const bool to_buyer = scenario.goal == Goal::Refund || scenario.goal == Goal::RuleForBuyer;
    const uint64_t fee = scenario.goal >= Goal::RuleForBuyer ? FEE : 0, winner = got[to_buyer ? 0 : 1];
    check(winner < AMOUNT - fee && winner >= AMOUNT - fee - MAX_NETWORK_FEE, std::string(to_buyer ? "the buyer" : "the seller") + " got everything but the fees");
    check(got[to_buyer ? 1 : 0] == 0, "the other side got nothing");
    check(got[2] == fee, "the arbiter got its fee only for a ruling");
    std::cout << "  note: network fee " << AMOUNT - fee - winner << " piconero" << std::endl;
    for(auto& party : parties) check(party->transport.stored_first, "the state was stored before anything was sent");
}

}

int main(int argc, char ** argv) {
    if(argc != 4) return 2;
    try {
        for(const Scenario& scenario : SCENARIOS) if(scenario.name == std::string(argv[1])) {
            fs::create_directories(argv[3]);
            Chain chain(argv[2], argv[3]);
            play(scenario, chain);
            std::cout << "RESULT " << argv[1] << " PASS" << std::endl;
            return 0;
        }
        std::cout << "unknown scenario" << std::endl;
        return 2;
    } catch(const std::exception& error) {
        std::cout << "RESULT " << argv[1] << " FAIL: " << error.what() << std::endl;
        return 1;
    }
}
