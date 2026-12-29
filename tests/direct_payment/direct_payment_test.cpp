// Offline: a buyer and a seller with real RSA keys, stand-ins for the DHT and both wallets.

#include "core/market/direct_payment.hpp"
#include "core/market/escrow_envelope.hpp"
#include "core/market/order_seal.hpp"
#include "core/crypto/rsa.hpp"
#include "core/crypto/sha3.hpp"

#include <iostream>
#include <set>

using namespace neroshop;

static int failures = 0;
#define CHECK(condition) do { if(!(condition)) { std::cerr << "FAIL line " << __LINE__ << ": " #condition "\n"; failures++; } } while(0)

// A signature names its signer and covers the whole text
static std::string signature_of(const std::string& address, const std::string& text) { return crypto::sha3_256(address + "\n" + text); }

struct Identity : EscrowIdentity {
    std::string name, public_pem, private_pem;
    explicit Identity(const std::string& name) : name(name) {
        EVP_PKEY * key = crypto::rsa_generate_keys_get();
        std::tie(public_pem, private_pem) = crypto::rsa_get_keys(key);
        EVP_PKEY_free(key);
    }
    std::string id() const override { return name; }
    std::string sign(const std::string& text) override { return signature_of(name, text); }
    bool verify(const std::string& text, const std::string& address, const std::string& signature) override { return signature == signature_of(address, text); }
    std::string public_key() const override { return public_pem; }
    std::string private_key() const override { return private_pem; }
    std::string payout_address() override { return ""; }
};

struct Dht {
    std::map<std::string, std::string> values, public_keys;
    std::map<std::string, std::set<std::string>> mailboxes;
    std::vector<std::string> order_keys;
    bool down = false;
    int publishes = 0;
    void add_order(const nlohmann::json& order) {
        const std::string value = order.dump();
        values[crypto::sha3_256(value)] = value;
        order_keys.push_back(crypto::sha3_256(value));
    }
    void add_message(const std::string& value) {
        const auto json = nlohmann::json::parse(value);
        values[crypto::sha3_256(value)] = value;
        mailboxes[json.at("recipient_id").get<std::string>()].insert(crypto::sha3_256(value));
    }
};

struct Transport : EscrowTransport {
    Dht& dht;
    explicit Transport(Dht& dht) : dht(dht) {}
    bool publish(const std::string& value) override { dht.publishes++; if(dht.down) return false; dht.add_message(value); return true; }
    std::vector<std::string> mailbox_keys(const std::string& mailbox) override { return { dht.mailboxes[mailbox].begin(), dht.mailboxes[mailbox].end() }; }
    std::string get(const std::string& key) override { return dht.values.count(key) ? dht.values[key] : ""; }
    std::string key_for(const std::string& value) override { return crypto::sha3_256(value); }
    std::vector<EscrowOrderInfo> lookup_order(const std::string&) override { return {}; }
    std::string lookup_public_key(const std::string& user_id) override { return dht.public_keys[user_id]; }
    std::string now() override { return "now"; }
    std::string expiration() override { return "later"; }
};

struct Wallet : PaymentWallet {
    uint32_t next = 0;
    std::map<uint32_t, Received> incoming;
    Address new_address(const std::string&) override { ++next; return { "sub" + std::to_string(next), next }; }
    bool offline = false;
    Received received(uint32_t index) override {
        if(offline) throw std::runtime_error("no connection to daemon");
        return incoming[index];
    }
    bool is_address(const std::string& address) override { return address.rfind("sub", 0) == 0; }
    uint32_t saved = 0; // addresses a restart would remember
    bool in_memory = false;
    void save() override { if(in_memory) throw std::runtime_error("wallet was not loaded from a file"); saved = next; }
};

static sqlite3 * open_memory() { sqlite3 * database = nullptr; sqlite3_open(":memory:", &database); return database; }

struct Side {
    Identity identity;
    Transport transport;
    Wallet wallet;
    sqlite3 * database = open_memory();
    int64_t time = 1000000;
    std::unique_ptr<DirectPayments> payments;
    Side(const std::string& name, Dht& dht) : identity(name), transport(dht) {
        dht.public_keys[name] = identity.public_pem;
        restart();
    }
    ~Side() { payments.reset(); sqlite3_close(database); }
    void restart() {
        payments = std::make_unique<DirectPayments>(database, identity, transport, wallet,
            [this] { return transport.dht.order_keys; }, [this] { return time; });
    }
    DirectPaymentState state(const std::string& order_id, const std::string& buyer) {
        const auto states = payments->states();
        const auto it = states.find({ order_id, buyer });
        return it == states.end() ? DirectPaymentState() : it->second;
    }
};

static nlohmann::json make_order(const std::string& id, const std::string& buyer, const std::string& seller,
    const std::string& option = "Finalize", bool marked = true) {
    nlohmann::json order = { {"metadata", "order"}, {"id", id}, {"customer_id", buyer}, {"payment_option", option},
        {"items", { { {"seller_id", seller} } } }, {"subtotal", 1.5}, {"discount", 0.0}, {"shipping_cost", 0.0}, {"notes", ""} };
    if(marked) order["payment_address"] = "subaddress";
    const std::string error = order_seal::seal(order, "", [&](const std::string& text) { return signature_of(buyer, text); });
    if(!error.empty()) { std::cerr << "seal: " << error << "\n"; failures++; }
    return order;
}

int main() {
    Dht dht;
    Side buyer("buyer", dht), seller("seller", dht);
    const uint64_t total = 1500000000000ULL;

    dht.add_order(make_order("a", "buyer", "seller"));
    dht.add_order(make_order("b", "buyer", "seller"));
    dht.add_order(make_order("old", "buyer", "seller", "Finalize", false)); // placed before this: paid to the main address
    dht.add_order(make_order("escrow", "buyer", "seller", "Escrow"));
    dht.add_order(make_order("other", "buyer", "somebody"));
    auto forged = make_order("forged", "buyer", "seller");
    forged["signature"] = "no";
    dht.add_order(forged);

    buyer.payments->watch("a", "seller");
    buyer.payments->watch("b", "seller");
    buyer.payments->poll();
    CHECK(buyer.state("a", "buyer").address.empty()); // the seller has not been online

    seller.payments->poll();
    CHECK(seller.wallet.next == 2); // only the two signed direct orders of this seller, placed by this version
    CHECK(seller.wallet.saved == 2);
    const std::string a = seller.state("a", "buyer").address, b = seller.state("b", "buyer").address;
    CHECK(!a.empty() && !b.empty() && a != b);
    for(const auto& [key, value] : dht.values) CHECK(value.find(a) == std::string::npos); // only the buyer can read it

    buyer.payments->poll();
    CHECK(buyer.state("a", "buyer").address == a);
    CHECK(buyer.state("b", "buyer").address == b);

    // Neither a restart nor another poll changes an address, and nothing is sent again right away
    seller.restart();
    const int sent = dht.publishes;
    seller.payments->poll();
    CHECK(seller.state("a", "buyer").address == a && seller.wallet.next == 2 && dht.publishes == sent);
    seller.time += 6 * 3600;
    seller.payments->poll();
    CHECK(dht.publishes == sent + 2);
    buyer.restart();
    CHECK(buyer.state("a", "buyer").address == a);

    // Payments, by address
    uint32_t index_a = a == "sub1" ? 1 : 2;
    seller.wallet.incoming[index_a] = { total, 0 };
    seller.payments->poll();
    CHECK(seller.state("a", "buyer").received == total && seller.state("a", "buyer").confirmed == 0);
    CHECK(seller.state("b", "buyer").received == 0);
    seller.time += 6 * 3600;
    const int before = dht.publishes;
    seller.payments->poll();
    CHECK(dht.publishes == before + 1); // a paid order is not sent again

    // Somebody else cannot put their address into an order: wrong signer, or not the seller of the order
    Dht trap;
    Side victim("victim", trap), honest("honest", trap), thief("thief", trap);
    trap.add_order(make_order("c", "victim", "thief")); // a copy of the order id under the thief's name
    thief.payments->poll();
    victim.payments->watch("c", "honest");
    victim.payments->poll();
    CHECK(!thief.state("c", "victim").address.empty());
    CHECK(victim.state("c", "victim").address.empty());

    // Nor by writing the seller's name into it: the signature is checked
    const nlohmann::json fake = { {"order_id", "c"}, {"buyer_id", "victim"}, {"seller_id", "honest"}, {"address", "sub666"},
        {"signature", signature_of("thief", "anything")} };
    trap.add_message(nlohmann::json{ {"metadata", "message"}, {"recipient_id", "payment:victim"},
        {"content", escrow_seal(victim.identity.public_pem, "payment:victim", fake.dump())} }.dump());
    victim.payments->poll();
    CHECK(victim.state("c", "victim").address.empty());

    // A node that does not answer: the address is kept and sent later
    Dht offline;
    Side late_buyer("lb", offline), late_seller("ls", offline);
    offline.add_order(make_order("d", "lb", "ls"));
    offline.down = true;
    late_seller.payments->poll();
    const std::string d = late_seller.state("d", "lb").address;
    offline.down = false;
    late_seller.time += 60;
    late_seller.payments->poll();
    late_buyer.payments->watch("d", "ls");
    late_buyer.payments->poll();
    CHECK(!d.empty() && late_buyer.state("d", "lb").address == d && late_seller.wallet.next == 1);

    // A wallet without a node cannot say what arrived. The address still reaches the buyer
    Dht unconnected;
    Side ub("ub", unconnected), us("us", unconnected);
    unconnected.add_order(make_order("f", "ub", "us"));
    us.wallet.offline = true;
    us.payments->poll();
    ub.payments->watch("f", "us");
    ub.payments->poll();
    CHECK(!ub.state("f", "ub").address.empty());
    us.wallet.offline = false;
    us.wallet.incoming[1] = { total, total };
    us.payments->poll();
    CHECK(us.state("f", "ub").confirmed == total);
    us.wallet.offline = true; // what was seen stays
    us.payments->poll();
    CHECK(us.state("f", "ub").confirmed == total);

    // A wallet that forgot the indexes it has used does not give two orders the same address
    late_seller.wallet.next = 0;
    offline.add_order(make_order("e", "lb", "ls"));
    late_seller.payments->poll();
    CHECK(late_seller.state("e", "lb").address == "sub2");

    // A wallet restored into memory cannot be saved. The buyer still gets the address
    late_seller.wallet.in_memory = true;
    offline.add_order(make_order("g", "lb", "ls"));
    late_seller.payments->poll();
    late_buyer.payments->watch("g", "ls");
    late_buyer.payments->poll();
    CHECK(!late_buyer.state("g", "lb").address.empty());

    // The worker shows what was found and stops at once
    struct Session : DirectPaymentWorker::Session {
        DirectPayments& value;
        explicit Session(DirectPayments& value) : value(value) {}
        DirectPayments& payments() override { return value; }
    };
    {
        std::mutex mutex;
        std::condition_variable changed;
        bool done = false;
        DirectPaymentWorker worker([&] { return std::make_unique<Session>(*buyer.payments); },
            [&] { std::lock_guard<std::mutex> lock(mutex); done = true; changed.notify_all(); }, std::chrono::hours(1));
        std::unique_lock<std::mutex> lock(mutex);
        CHECK(changed.wait_for(lock, std::chrono::seconds(10), [&] { return done; }));
        CHECK((worker.states()[{ "a", "buyer" }].address == a));
    }

    if(failures) return 1;
    std::cout << "direct_payment_test: ok\n";
    return 0;
}
