// Offline shipping over the same encrypted mailbox as direct payments.
#include "lab.hpp"
#include "../fake_multisig_wallet.hpp"
#include "core/market/order_seal.hpp"

using namespace lab;
#define CHECK(condition) do { if(!(condition)) throw std::runtime_error("line " + std::to_string(__LINE__) + ": " #condition); } while(0)

constexpr uint64_t due = order_seal::PICONERO_PER_XMR;

struct Wallet : DirectWallet {
    std::string owner;
    std::vector<DirectAddress> addresses{{0, "primary", ""}};
    std::vector<DirectTransfer> transfers;
    explicit Wallet(std::string name) : owner(std::move(name)) {}
    bool ready() override { return true; }
    std::string network() override { return "testnet"; }
    bool valid(const std::string& a) override { return a.find("sub-") == 0; }
    std::vector<DirectAddress> list() override { return addresses; }
    std::string address_at(unsigned n) override { return "sub-" + owner + std::to_string(n); }
    DirectAddress create(const std::string& label) override {
        const auto n = static_cast<unsigned>(addresses.size());
        addresses.push_back({n, address_at(n), label});
        return addresses.back();
    }
    void set_label(unsigned n, const std::string& label) override { addresses.at(n).label = label; }
    void save() override {}
    std::vector<DirectTransfer> incoming() override { return transfers; }
    std::vector<DirectTransfer> outgoing() override { return {}; } // payment made elsewhere
};

static OrderView card(Party& p) { return p.escrow->orders().at(0); }

struct Store {
    Dht dht;
    FakeChain chain;
    EscrowArbiter market{"arbiter", "fee", 50};
    Wallet sw{"seller"}, bw{"buyer"};
    Party seller, buyer;
    std::string value, hash, terms;
    EscrowSessionFactory factory(const std::string& name) {
        EscrowWalletSource wallets;
        wallets.open = [this, name](const EscrowTerms&, EscrowRole, bool) {
            return std::make_unique<FakeMultisigWallet>(chain, name);
        };
        return make_escrow_session_factory(wallets, {}, [] { return now; });
    }
    explicit Store(const std::string& option = "Finalize", const std::string& status = "New")
        : seller(dht, std::make_unique<Identity>(dht, "seller"), "seller.db", factory("seller"), market),
          buyer(dht, std::make_unique<Identity>(dht, "buyer"), "buyer.db", factory("buyer"), market) {
        json order = {{"id", "a"}, {"customer_id", "buyer"}, {"created_at", "2026-12-01"}, {"status", status},
            {"metadata", "order"}, {"payment_option", option}, {"payment_coin", "XMR"},
            {"subtotal", 1.0}, {"shipping_cost", 0.0}, {"discount", 0.0},
            {"items", {{{"seller_id", "seller"}, {"listing_key", "abc"}, {"quantity", 1}}}}};
        CHECK(order_seal::seal(order, "", [&](const auto& text) { return buyer.identity->sign(text); }).empty());
        value = order.dump();
        hash = escrow_hash(value);
        terms = escrow_hash(order_seal::signed_text(order));
        seller.enabled = buyer.enabled = option != "Finalize";
        restart();
    }
    void restart() {
        seller.restart();
        buyer.restart();
        seller.escrow->set_direct(sw, [this](const auto&) { return std::vector<OrderValue>{{false, value}}; });
        buyer.escrow->set_direct(bw, [this](const auto&) { return std::vector<OrderValue>{{true, value}}; });
        seller.escrow->poll();
        buyer.escrow->poll();
    }
    void pay() {
        sw.transfers = {{sw.address_at(1), due, true}};
        seller.escrow->poll();
        buyer.escrow->poll();
        seller.escrow->poll();
    }
    std::string ship(const std::string& tracking = "") { return seller.escrow->mark_as_shipped(hash, tracking); }
    std::string receive() { return buyer.escrow->confirm_received(hash); }

    // Send a fresh envelope, including when replaying an old signed payload.
    void send(Party& to, EscrowIdentity& from, const json& payload, bool valid = true,
              const std::string& other = "") {
        const auto id = to.identity->id();
        EscrowEnvelope e;
        e.recipient_id = id;
        e.sender_key = from.public_key();
        e.message.order_id = "shipping:a";
        e.message.terms_hash = other.empty() ? terms : other;
        e.message.type = id == "buyer" ? "order-shipped-v1" : "order-received-v1";
        e.message.sender_id = from.id();
        e.message.payload = payload.dump();
        e.signature = valid ? from.sign(escrow_signing_text(e)) : "invalid";
        const auto blob = escrow_seal(to.identity->public_key(), id, escrow_envelope_to_json(e).dump());
        for(const auto& value : escrow_split(blob, escrow_mailbox(id), to.transport.now(), to.transport.expiration()))
            dht.store(value);
        to.escrow->poll();
    }
};

static void payment_gate() {
    Store s;
    CHECK(!s.seller.escrow->mark_as_shipped(escrow_hash("unknown"), "").empty());
    CHECK(!s.buyer.escrow->confirm_received(escrow_hash("unknown")).empty());
    CHECK(!s.ship().empty() && !s.receive().empty());
    s.sw.transfers = {{s.sw.address_at(1), due-1, true}};
    s.seller.escrow->poll();
    CHECK(!card(s.seller).can_ship && !s.ship().empty());
    s.sw.transfers.push_back({s.sw.address_at(1), 1, false, true});
    s.seller.escrow->poll();
    CHECK(!card(s.seller).can_ship && !s.ship().empty());
    s.pay();
    CHECK(card(s.seller).can_ship && !card(s.buyer).can_ship);
    CHECK(!s.buyer.escrow->mark_as_shipped(s.hash, "").empty());
    CHECK(!s.seller.escrow->confirm_received(s.hash).empty() && !s.receive().empty());
    s.sw.transfers.clear(); // the last poll is no longer reliable
    CHECK(!s.ship().empty());
}

static void unexpected_messages() {
    Store s;
    Identity stranger(s.dht, "stranger");
    auto& seller = *s.seller.identity;
    auto& buyer = *s.buyer.identity;
    const json shipped{{"network", "testnet"}, {"seq", 1}, {"tracking", "First"}};
    const json received{{"network", "testnet"}, {"seq", 1}};
    s.pay();
    s.send(s.buyer, seller, shipped, false);
    s.send(s.buyer, stranger, shipped);
    s.send(s.buyer, seller, shipped, true, escrow_hash("different order"));
    const json invalid{{"tracking", std::string(513, 'x')}, {"network", "mainnet"}, {"seq", 0}};
    for(const auto& field : invalid.items()) {
        auto wrong = shipped;
        wrong[field.key()] = field.value();
        s.send(s.buyer, seller, wrong);
    }
    CHECK(card(s.buyer).shipping_status.empty() && !card(s.buyer).can_receive);
    s.send(s.seller, buyer, received); // the buyer cannot complete an unshipped order
    CHECK(card(s.seller).shipping_status.empty());
    CHECK(s.ship().empty()); // no tracking number needed
    s.seller.escrow->poll();
    s.buyer.escrow->poll();
    CHECK(card(s.buyer).shipping_status == "shipped" && card(s.buyer).tracking.empty());
    s.send(s.seller, buyer, received, false);
    s.send(s.seller, stranger, received);
    s.send(s.seller, buyer, received, true, escrow_hash("different order"));
    s.send(s.seller, buyer, {{"network", "testnet"}, {"seq", 2}});
    CHECK(card(s.seller).shipping_status == "shipped");
}

static void shipping_before_receipt() {
    Store s;
    s.send(s.buyer, *s.seller.identity, {{"network", "testnet"}, {"seq", 1}, {"tracking", "First"}});
    CHECK(card(s.buyer).shipping_status.empty() && !s.receive().empty());
    s.pay();
    CHECK(card(s.buyer).can_receive && card(s.buyer).tracking == "First");
}

static void delivery() {
    Store s;
    s.pay();
    CHECK(card(s.buyer).direct == "paid"); // no outgoing history, signed seller receipt only
    std::string tracking = u8"Test parcel\n<a href='https://example.org'>Å & \"2\"</a>";
    tracking.resize(512, 'x');
    CHECK(!s.ship(tracking + "x").empty());
    CHECK(!s.ship(std::string("A\0B", 3)).empty());
    CHECK(card(s.seller).shipping_status.empty());
    auto& dht = s.dht;
    dht.public_keys.clear(); // no new key lookup while the other side is offline
    dht.said.clear();
    dht.drop_percent = 100;
    CHECK(s.ship(tracking).empty() && s.ship(tracking).empty());
    s.seller.escrow->poll();
    CHECK(card(s.seller).shipping_pending && card(s.seller).shipping_status == "shipped");
    CHECK(card(s.seller).tracking == tracking && s.seller.transport.stored_first);

    EscrowReassembler parts;
    for(const auto& [key, value] : dht.said) {
        CHECK(!contains(value, "Test parcel"));
        parts.add(key, value);
    }
    const auto messages = parts.complete();
    CHECK(messages.size() == 1);
    const auto& blob = messages[0].first;
    CHECK(!escrow_open(s.seller.identity->private_key(), "buyer", blob));
    const auto opened = escrow_open(s.buyer.identity->private_key(), "buyer", blob);
    CHECK(opened);
    const auto first = escrow_envelope_from_json(json::parse(*opened));
    CHECK(first.message.type == "order-shipped-v1" && first.message.order_id == "shipping:a");
    CHECK(first.message.terms_hash == s.terms && first.message.sender_id == "seller");
    CHECK(s.buyer.identity->verify(escrow_signing_text(first), "seller", first.signature));
    const auto payload = json::parse(first.message.payload);
    CHECK(payload["tracking"] == tracking && payload["seq"] == 1);

    // A month offline outlasts the DHT values. The saved outbox renews the message.
    dht.mail.clear();
    dht.values.clear();
    dht.drop_percent = 0;
    dht.wait(32 * 86400);
    s.sw.addresses.resize(1); // seed login with local SQLite files, no wallet cache
    s.restart();
    CHECK(card(s.buyer).shipping_status == "shipped" && card(s.buyer).can_receive);
    CHECK(card(s.buyer).tracking == tracking && card(s.seller).tracking == tracking);
    s.seller.escrow->poll();
    CHECK(!card(s.seller).shipping_pending && card(s.seller).can_ship);

    CHECK(s.ship("Corrected").empty());
    s.seller.escrow->poll();
    s.buyer.escrow->poll();
    s.send(s.buyer, *s.seller.identity, payload);
    CHECK(card(s.buyer).tracking == "Corrected");
    s.seller.escrow->poll();
    dht.said.clear();
    dht.drop_percent = 100;
    CHECK(s.receive().empty() && s.receive().empty());
    s.buyer.escrow->poll();
    CHECK(card(s.buyer).shipping_status == "completed" && !card(s.buyer).can_receive);
    CHECK(card(s.buyer).shipping_pending && card(s.seller).shipping_status == "shipped");
    EscrowReassembler confirmations;
    for(const auto& [key, value] : dht.said) confirmations.add(key, value);
    CHECK(confirmations.complete().size() == 1);
    dht.drop_percent = 0;
    dht.wait(120);
    s.restart();
    s.seller.escrow->poll();
    s.buyer.escrow->poll();
    CHECK(!card(s.buyer).shipping_pending && !card(s.seller).can_ship);
    CHECK(!s.ship("Too late").empty());
    s.send(s.buyer, *s.seller.identity, payload);
    s.restart();
    for(auto p : {&s.buyer, &s.seller}) {
        CHECK(card(*p).shipping_status == "completed" && card(*p).tracking == "Corrected");
    }
}

static void lost_ack() {
    Store s;
    s.pay();
    s.dht.public_keys.clear(); // only the keys learned from signed messages remain
    CHECK(s.ship("Parcel").empty());
    s.buyer.escrow->poll();
    s.dht.mail.clear(); // lose the mailbox ACK after delivery
    s.dht.values.clear();
    CHECK(s.receive().empty());
    s.seller.escrow->poll();
    CHECK(card(s.seller).shipping_status == "completed" && !card(s.seller).shipping_pending);
}

static void upgrade_paid_sale() {
    Store s;
    s.pay();
    // A database from before shipping support has already sent the full receipt.
    CHECK(sqlite3_exec(s.seller.database, "DROP TABLE order_shipping", nullptr, nullptr, nullptr) == SQLITE_OK);
    s.restart();
    s.seller.transport.on_direct_key = [](const auto&) { return std::string{}; };
    CHECK(!s.ship().empty() && card(s.seller).shipping_status.empty());
    s.seller.transport.on_direct_key = {};
    CHECK(s.ship().empty());
    s.buyer.escrow->poll();
    CHECK(card(s.buyer).can_receive);
}

// A correction and a confirmation can be in flight at the same time.
static void crossed_updates() {
    Store s;
    s.pay();
    s.seller.power.off = true;
    CHECK(!s.ship("Not saved").empty());
    s.restart();
    CHECK(card(s.seller).shipping_status.empty() && card(s.buyer).shipping_status.empty());
    CHECK(s.ship("Original").empty());
    s.buyer.escrow->poll();
    CHECK(s.receive().empty());
    CHECK(s.ship("Corrected").empty());
    s.seller.escrow->poll();
    s.buyer.escrow->poll();
    for(auto p : {&s.buyer, &s.seller}) {
        CHECK(card(*p).shipping_status == "completed" && card(*p).tracking == "Corrected");
    }
}

static void unfunded_escrow() {
    Store s("Multisig");
    s.dht.orders["a"].push_back({"buyer", "seller", due});
    CHECK(s.buyer.escrow->offer("a", due, EscrowMode::TwoOfTwo, "seller", {}, now).empty());
    s.seller.escrow->poll();
    CHECK(s.seller.escrow->accept("a").empty());
    for(int i = 0; i < 20 && s.buyer.record("a").status.phase != "awaiting_deposit"; ++i) {
        s.seller.escrow->poll();
        s.buyer.escrow->poll();
    }
    CHECK(s.buyer.record("a").status.phase == "awaiting_deposit");
    CHECK(!s.ship().empty());
    s.send(s.buyer, *s.seller.identity, {{"network", "testnet"}, {"seq", 1}, {"tracking", "Early"}});
    CHECK(card(s.buyer).shipping_status.empty() && card(s.buyer).tracking.empty());
}

// Run real escrow sessions against the fake chain. Shipping is never a release.
static void escrow(EscrowMode mode, Goal goal, bool ship_first) {
    const bool with_arbiter = mode == EscrowMode::TwoOfThree;
    Store s(with_arbiter ? "Escrow" : "Multisig");
    Party arbiter(s.dht, std::make_unique<Identity>(s.dht, "arbiter"), "arbiter.db", s.factory("arbiter"), s.market);
    Order order{"a", mode, goal, due, [&](const auto& address, uint64_t amount) { s.chain.deposit(address, amount); }};
    s.dht.orders["a"].push_back({"buyer", "seller", due});
    CHECK(!s.ship().empty());
    for(int i = 0; i < 40 && !card(s.seller).can_ship; ++i) {
        for(auto p : {&s.buyer, &s.seller, &arbiter}) {
            p->escrow->poll();
            if(p->record("a").status.phase != "funded") click(order, *p, s.buyer, s.seller, arbiter);
        }
    }
    CHECK(card(s.seller).can_ship);
    if(goal == Goal::RuleForBuyer) {
        CHECK(s.seller.escrow->open_dispute("a").empty());
        CHECK(!s.ship().empty());
        return;
    }
    if(goal == Goal::Refund) {
        CHECK(s.seller.escrow->request_refund("a").empty());
        CHECK(!s.ship().empty());
    } else if(ship_first) {
        CHECK(s.ship("Escrow parcel").empty());
        s.seller.escrow->poll();
        s.buyer.escrow->poll();
        CHECK(s.buyer.record("a").status.phase == "funded");
        s.buyer.escrow->poll(); // the inbox can run before the first funded wallet refresh
        CHECK(card(s.buyer).shipping_status == "shipped" && card(s.buyer).tracking == "Escrow parcel");
        CHECK(!card(s.buyer).can_receive && !s.receive().empty());
        s.send(s.seller, *s.buyer.identity, {{"network", "testnet"}, {"seq", 1}});
        CHECK(card(s.seller).shipping_status == "shipped");
        CHECK(s.buyer.record("a").status.phase == "funded" && s.chain.relayed.empty());
    }
    s.chain.confirmed = true;
    CHECK(run(order, s.buyer, s.seller, arbiter).empty());
    CHECK(s.chain.relayed.size() == 1);
    const auto fee = with_arbiter ? due / 200 : 0;
    CHECK(s.chain.paid.at(goal == Goal::Refund ? "sub-buyer1" : "sub-seller1") == due - s.chain.fee - fee);
    if(fee) CHECK(s.chain.paid.at("fee") == fee);
    s.restart();
    for(auto p : {&s.buyer, &s.seller}) {
        CHECK(card(*p).shipping_status == (goal == Goal::Refund ? "refunded" : "completed"));
        CHECK(!card(*p).can_ship && !card(*p).can_receive);
    }
}

int main() {
    payment_gate();
    for(const auto status : {"Cancelled", "Refunding", "Refunded", "Disputed", "Completed"}) {
        Store s("Finalize", status);
        s.pay();
        CHECK(!card(s.seller).can_ship && !s.ship().empty());
    }
    unexpected_messages();
    shipping_before_receipt();
    delivery();
    lost_ack();
    upgrade_paid_sale();
    crossed_updates();
    unfunded_escrow();
    escrow(EscrowMode::TwoOfTwo, Goal::Release, true);
    escrow(EscrowMode::TwoOfTwo, Goal::Refund, false);
    escrow(EscrowMode::TwoOfThree, Goal::Release, true);
    escrow(EscrowMode::TwoOfThree, Goal::Release, false); // release without a shipping message
    escrow(EscrowMode::TwoOfThree, Goal::RuleForBuyer, false);
    std::puts("shipping_test: ok");
}
