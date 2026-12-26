// One participant of an escrow order, driven by lab.py over stdin. It does what the GUI does, without Qt.
// Real code: DhtEscrowTransport and the IPC client (the neroshopd on this machine is asked for every record),
// EscrowWorker with its normal schedule, EscrowController, EscrowSession, default_escrow_session_factory.
// Different from the GUI: the identity below makes the same wallet calls as UserEscrowIdentity, which needs
// the whole User class, and the clicks come from the lab.
//
//   escrow_tor_party party <daemon rpc uri> <directory>
//   escrow_tor_party bank <daemon rpc uri> <directory>     mines, and pays the buyer
//
// Answers and events are lines that start with "@@", everything else on stdout is log output of the libraries.
// All wallets are throw-away wallets on a private regtest chain.

#include "gui/escrow_dht.hpp"
#include "core/crypto/rsa.hpp"
#include "core/crypto/sha3.hpp"
#include "core/market/escrow_session_adapter.hpp"
#include "core/protocol/transport/client.hpp"
#include "core/tools/timestamp.hpp"
#include "core/wallet/monero/signature.hpp"
#include "neroshop_config.hpp"

#include <daemon/monero_daemon_rpc.h>
#include <wallet/monero_wallet_full.h>

#include <openssl/evp.h>
#include <unistd.h>

#include <chrono>
#include <csignal>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <thread>

namespace fs = std::filesystem;
using namespace neroshop;
using nlohmann::json;

namespace {

constexpr auto NETWORK = monero::monero_network_type::MAINNET; // regtest uses mainnet address prefixes
using MainWallet = std::unique_ptr<monero::monero_wallet_full>;

double seconds() { return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count(); }

std::mutex output;
void emit(json line) {
    line["t"] = seconds();
    const std::string text = "\n@@" + line.dump(-1, ' ', false, json::error_handler_t::replace) + "\n";
    std::lock_guard<std::mutex> lock(output);
    for(size_t done = 0; done < text.size();) {
        const ssize_t n = ::write(STDOUT_FILENO, text.data() + done, text.size() - done);
        if(n <= 0) return;
        done += n;
    }
}

std::string read_file(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    return std::string(std::istreambuf_iterator<char>(file), {});
}

struct Chain {
    std::string uri;
    std::shared_ptr<monero::monero_rpc_connection> connection() const { return std::make_shared<monero::monero_rpc_connection>(uri); }
    MainWallet create(const std::string& path) const {
        monero::monero_wallet_config config;
        config.m_path = path;
        config.m_password = std::string("ordinary");
        config.m_network_type = NETWORK;
        config.m_regtest = true;
        config.m_server = connection();
        return MainWallet(monero::monero_wallet_full::create_wallet(config));
    }
    // An ordinary wallet remembers the height of the daemon for 30 seconds. A new connection makes it ask again.
    void sync(monero::monero_wallet_full& wallet) const {
        monero::monero_daemon_rpc daemon(uri);
        wallet.set_daemon_connection(connection());
        const uint64_t target = daemon.get_height();
        for(int i = 0; i < 3 && wallet.get_height() < target; ++i) wallet.sync();
        if(wallet.get_height() < target) throw std::runtime_error("an ordinary wallet does not sync");
    }
    uint64_t pay(monero::monero_wallet_full& from, const std::string& address, uint64_t amount) const { // returns the network fee
        sync(from);
        monero::monero_tx_config config;
        config.m_account_index = 0;
        config.m_address = address;
        config.m_amount = amount;
        config.m_relay = true;
        return from.create_tx(config)->m_fee.get();
    }
};

int bank(const Chain& chain) {
    monero::monero_daemon_rpc daemon(chain.uri);
    MainWallet miner = chain.create("");
    const std::string address = miner->get_primary_address();
    const auto mine = [&](int blocks) { while(blocks-- > 0) daemon.generate_blocks(address, 1); };
    mine(130); // 60 blocks to unlock a mining reward, and enough outputs for the rings
    emit({ {"ev", "ready"} });
    for(std::string line; std::getline(std::cin, line);) {
        try {
            const json q = json::parse(line);
            if(q.at("do") == "mine") mine(q.at("blocks").get<int>());
            if(q.at("do") == "fund") {
                for(int i = 0; i < 2; ++i) chain.pay(*miner, q.at("address").get<std::string>(), q.at("amount").get<uint64_t>());
                mine(11);
            }
            emit({ {"ev", "reply"}, {"height", daemon.get_height()} });
        } catch(const std::exception& e) {
            emit({ {"ev", "reply"}, {"error", e.what()} });
        }
    }
    return 0;
}

// Same calls as UserEscrowIdentity in src/gui/escrow_dht.cpp
class WalletIdentity : public EscrowIdentity {
public:
    monero::monero_wallet_full& wallet;
    std::string public_pem, private_pem;
    WalletIdentity(monero::monero_wallet_full& wallet, const fs::path& dir) : wallet(wallet) {
        if(!fs::exists(dir / "private.pem")) {
            EVP_PKEY * key = neroshop::crypto::rsa_generate_keys_get();
            std::ofstream(dir / "public.pem") << neroshop::crypto::rsa_get_public_key(key);
            std::ofstream(dir / "private.pem") << neroshop::crypto::rsa_get_private_key(key);
            EVP_PKEY_free(key);
        }
        public_pem = read_file(dir / "public.pem");
        private_pem = read_file(dir / "private.pem");
    }
    std::string id() const override { return wallet.get_primary_address(); }
    std::string sign(const std::string& text) override { return wallet.sign_message(text, monero::monero_message_signature_type::SIGN_WITH_SPEND_KEY, 0, 0); }
    bool verify(const std::string& text, const std::string& address, const std::string& signature) override {
        try { return is_spend_key_signature(wallet.verify_message(text, address, signature)); } catch(const std::exception&) { return false; }
    }
    std::string public_key() const override { return public_pem; }
    std::string private_key() const override { return private_pem; }
    std::string payout_address() override { return wallet.create_subaddress(0, "neroshop escrow").m_address.get(); }
};

// The real transport, plus a line per request
class CountedTransport : public DhtEscrowTransport {
public:
    bool publish(const std::string& value) override {
        const double start = seconds();
        const bool ok = DhtEscrowTransport::publish(value);
        note("put", key_for(value), value.size(), ok, start);
        return ok;
    }
    std::string get(const std::string& key) override {
        const double start = seconds();
        const std::string value = DhtEscrowTransport::get(key);
        note("get", key, value.size(), !value.empty() && key_for(value) == key, start);
        return value;
    }
private:
    static void note(const char * what, const std::string& key, size_t bytes, bool ok, double start) {
        emit({ {"ev", "dht"}, {"op", what}, {"key", key.substr(0, 8)}, {"bytes", bytes}, {"ok", ok}, {"s", std::round((seconds() - start) * 100) / 100} });
    }
};

int party(const Chain& chain, const fs::path& dir) {
    fs::create_directories(dir);
    const std::string path = (dir / "main").string();
    const bool returning = fs::exists(path + ".keys");
    MainWallet wallet = returning ? MainWallet(monero::monero_wallet_full::open_wallet(path, "ordinary", NETWORK, true)) : chain.create(path);
    if(returning) wallet->set_daemon_connection(chain.connection());
    auto identity = std::make_shared<WalletIdentity>(*wallet, dir);

    Client * client = Client::get_main_client(); // the daemon stops when this connection closes
    bool connected = false;
    for(int i = 0; i < 300 && !connected; ++i) {
        connected = client->connect(NEROSHOP_IPC_DEFAULT_PORT, "127.0.0.1");
        if(!connected) std::this_thread::sleep_for(std::chrono::milliseconds(500));
    }
    if(!connected) throw std::runtime_error("no connection to neroshopd");
    emit({ {"ev", "ready"}, {"id", identity->id()}, {"payout", identity->payout_address()} });

    CountedTransport records; // for everything that is not escrow: the user record and the order
    const auto verifier = [identity](const std::string& message, const std::string& address, const std::string& signature) {
        return identity->verify(message, address, signature);
    };
    records.set_order_verifier(verifier);
    std::unique_ptr<EscrowWorker> worker;
    std::mutex snapshots;
    const auto show = [&] {
        std::lock_guard<std::mutex> lock(snapshots);
        if(!worker) return;
        const EscrowSnapshot s = worker->snapshot();
        for(const auto& r : s.records) {
            const auto error = s.errors.find(r.ref);
            emit({ {"ev", "snap"}, {"ref", r.ref}, {"stage", r.stage}, {"phase", r.status.phase}, {"state", r.status.state}, {"notice", r.status.notice},
                {"alarm", r.status.alarm}, {"error", r.error}, {"click_error", error != s.errors.end() ? error->second : ""},
                {"pending", s.pending.count(r.ref) > 0}, {"confirm", r.status.needs_confirmation}, {"finished", r.finished},
                {"address", r.status.address.empty() ? "" : escrow_hash(r.status.address).substr(0, 12)} });
        }
    };
    const auto start_escrow = [&](const EscrowArbiter& arbiter) { // UserManager::startEscrow()
        const std::string file = neroshop::get_default_database_path() + "/escrow.db";
        const EscrowSessionFactory sessions = default_escrow_session_factory(*wallet, neroshop::get_default_config_path() + "/escrow", true);
        const auto build = [identity, arbiter, file, sessions, verifier]() -> std::shared_ptr<EscrowController> {
            struct State {
                std::shared_ptr<WalletIdentity> identity;
                CountedTransport transport;
                sqlite3 * database = nullptr;
                std::unique_ptr<EscrowController> controller;
                ~State() { controller.reset(); sqlite3_close(database); }
            };
            auto state = std::make_shared<State>();
            state->identity = identity;
            state->transport.set_order_verifier(verifier);
            state->database = open_escrow_database(file);
            state->controller = std::make_unique<EscrowController>(state->database, *state->identity, state->transport, sessions, true, arbiter);
            return std::shared_ptr<EscrowController>(state, state->controller.get());
        };
        std::unique_ptr<EscrowWorker> created = std::make_unique<EscrowWorker>(build, show);
        { std::lock_guard<std::mutex> lock(snapshots); worker = std::move(created); }
        show();
    };

    for(std::string line; std::getline(std::cin, line);) {
        json reply = { {"ev", "reply"} };
        try {
            const json q = json::parse(line);
            const std::string what = q.at("do");
            if(what == "register") {
                const json user { {"monero_address", identity->id()}, {"public_key", identity->public_key()}, {"signature", identity->sign(identity->id())},
                    {"created_at", timestamp::get_current_utc_timestamp()}, {"metadata", "user"} };
                reply["ok"] = records.publish(user.dump());
            } else if(what == "knows") {
                reply["ok"] = !records.lookup_public_key(q.at("id")).empty();
            } else if(what == "start") {
                EscrowArbiter arbiter;
                arbiter.id = q.at("arbiter");
                arbiter.fee_address = q.at("fee_address");
                start_escrow(arbiter);
            } else if(what == "order") { // Order::create_order() and Serializer::serialize() in short
                const std::string id = q.at("order"), seller = q.at("seller");
                const double amount = q.at("amount").get<uint64_t>() * 1e-12;
                json order { {"id", id}, {"created_at", timestamp::get_current_utc_timestamp()}, {"status", "New"}, {"customer_id", identity->id()},
                    {"subtotal", amount}, {"discount", 0.0}, {"shipping_cost", 0.0}, {"total", amount}, {"payment_option", q.at("two_of_three") == true ? "Escrow" : "Multisig"},
                    {"payment_coin", "Monero"}, {"delivery_option", "Delivery"}, {"notes", "1 Test Street"}, {"metadata", "order"},
                    {"items", json::array({ { {"listing_key", std::string(64, 'a')}, {"quantity", 1}, {"seller_id", seller} } })} };
                const std::string error = order_seal::seal(order, records.lookup_public_key(seller), [&](const std::string& text) { return identity->sign(text); });
                if(!error.empty()) throw std::runtime_error(error);
                int tries = 0; // like send_order() in order.cpp
                bool sent = false;
                while(!sent && tries < 3) { sent = records.publish(order.dump()); ++tries; }
                reply["ok"] = sent;
                reply["tries"] = tries;
                reply["bytes"] = order.dump().size();
                reply["amount"] = order.at("total_piconero");
            } else if(what == "click") {
                const std::string id = q.at("order"), button = q.at("button");
                EscrowWorker::Action action;
                if(button == "offer") {
                    const uint64_t amount = q.at("amount");
                    const std::string seller = q.at("seller");
                    EscrowArbiter arbiter;
                    arbiter.id = q.at("arbiter");
                    arbiter.fee_address = q.at("fee_address");
                    const EscrowMode mode = q.at("two_of_three") == true ? EscrowMode::TwoOfThree : EscrowMode::TwoOfTwo;
                    action = [=](EscrowController& c) { return c.offer(id, amount, mode, seller, arbiter, std::time(nullptr)); };
                } else if(button == "accept") action = [=](EscrowController& c) { return c.accept(id); };
                else if(button == "release") action = [=](EscrowController& c) { return c.approve_release(id); };
                else if(button == "refund") action = [=](EscrowController& c) { return c.request_refund(id); };
                else if(button == "dispute") action = [=](EscrowController& c) { return c.open_dispute(id); };
                else if(button == "buyer_wins") action = [=](EscrowController& c) { return c.rule_dispute(id, EscrowRole::Buyer); };
                else if(button == "confirm") action = [=](EscrowController& c) { return c.confirm_ruling(id); };
                else if(button == "pay") { // in the worker's thread, because it uses the main wallet too
                    const uint64_t amount = q.at("amount");
                    action = [=, &chain, &wallet](EscrowController& c) -> std::string {
                        const auto record = c.find(id);
                        if(!record || record->status.address.empty()) return "no address to pay to";
                        const uint64_t fee = chain.pay(*wallet, record->status.address, amount);
                        emit({ {"ev", "paid"}, {"spent", amount + fee} });
                        return "";
                    };
                } else throw std::runtime_error("no such button");
                reply["ok"] = worker && worker->submit(id, std::move(action));
            } else if(what == "balance") {
                chain.sync(*wallet);
                reply["balance"] = wallet->get_balance();
            } else if(what == "stop") { // the end of the order: nobody else uses the wallet any more
                std::unique_ptr<EscrowWorker> old;
                { std::lock_guard<std::mutex> lock(snapshots); old = std::move(worker); }
                old.reset();
            } else throw std::runtime_error("no such command");
        } catch(const std::exception& e) {
            reply["error"] = e.what();
        }
        emit(reply);
    }
    std::unique_ptr<EscrowWorker> old;
    { std::lock_guard<std::mutex> lock(snapshots); old = std::move(worker); }
    old.reset();
    wallet->close(true);
    return 0;
}

}

int main(int argc, char ** argv) {
    if(argc != 4) { std::cerr << "usage: escrow_tor_party party|bank <daemon rpc uri> <directory>\n"; return 2; }
    std::signal(SIGPIPE, SIG_IGN);
    try {
        const Chain chain { argv[2] };
        return std::string(argv[1]) == "bank" ? bank(chain) : party(chain, argv[3]);
    } catch(const std::exception& e) {
        emit({ {"ev", "died"}, {"error", e.what()} });
        return 1;
    }
}
