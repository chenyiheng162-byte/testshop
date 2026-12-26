// Ways to lose money in an escrow, played against EscrowSession with the fake wallet.
// No monero-cpp, no network, no real funds. Every check states the SAFE behaviour.
//   c++ -std=c++17 -DFMT_HEADER_ONLY -Isrc -Iexternal/json/single_include -Iexternal/fmt/include
//       tests/escrow_loss_test.cpp src/core/market/escrow_session.cpp src/core/crypto/sha256.cpp -lcrypto

#include "../src/core/market/escrow_session.hpp"
#include "fake_multisig_wallet.hpp"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <deque>
#include <random>

using namespace neroshop;
using json = nlohmann::json;

static const EscrowRole B = EscrowRole::Buyer, S = EscrowRole::Seller, A = EscrowRole::Arbiter;
static const uint64_t XMR = 1000000000000, amount = XMR;
struct Crash {}; // power loss
#ifdef NO_LEAVE_SURPLUS // B before the fixes
#define LEAVE_SURPLUS(action, ...) [](EscrowSession& s) { return s.action(__VA_ARGS__); }
#else
#define LEAVE_SURPLUS(action, ...) [](EscrowSession& s) { return s.action(__VA_ARGS__, true); }
#endif

static const char * current = "";
static bool failed = false;
#define SAFE(condition) do { if(!(condition)) { failed = true; std::printf("  %s line %d: expected %s\n", current, __LINE__, #condition); } } while(0)

// Rules of wallet2 that the plain fake does not have (read from the pinned monero 3e9d5d24):
//  - make_multisig, exchange_multisig_keys and sign_multisig_tx store the wallet file themselves
//  - our own key exchange message handed back to us is skipped, not refused
class StrictWallet : public FakeMultisigWallet {
    std::vector<std::string> own;
    std::vector<std::string> others(const std::vector<std::string>& peers) const {
        std::vector<std::string> list;
        for(const auto& peer : peers) if(std::find(own.begin(), own.end(), peer) == own.end()) list.push_back(peer);
        return list;
    }
    std::string keep(std::string hex) { if(!hex.empty()) own.push_back(hex); return hex; }
public:
    std::function<void()> after_make, after_sign, after_create;
    int fail_create = 0; // the node does not answer this many times
    using FakeMultisigWallet::FakeMultisigWallet;
    std::string prepare() override { return keep(FakeMultisigWallet::prepare()); }
    std::string make(const std::vector<std::string>& peers, int threshold) override {
        std::string hex = keep(FakeMultisigWallet::make(others(peers), threshold));
        save();
        if(after_make) after_make();
        return hex;
    }
    std::string exchange(const std::vector<std::string>& peers) override {
        std::string hex = keep(FakeMultisigWallet::exchange(others(peers)));
        save();
        return hex;
    }
    std::string create_payout(const std::vector<Payout>& payouts, bool subtract_fee_from_first) override {
        if(fail_create > 0) { fail_create--; throw std::runtime_error("no daemon"); }
        std::string hex = FakeMultisigWallet::create_payout(payouts, subtract_fee_from_first);
        save();
        if(after_create) after_create();
        return hex;
    }
    SignResult sign(const std::string& hex) override {
        SignResult result = FakeMultisigWallet::sign(hex);
        save();
        if(after_sign) after_sign();
        return result;
    }
};

struct Party {
    EscrowRole role;
    std::string id, disk;
    EscrowPolicy policy;
    std::unique_ptr<StrictWallet> wallet;
    std::unique_ptr<EscrowSession> session;
    bool crash_on_persist = false;
};

struct World {
    FakeChain chain;
    EscrowTerms terms;
    std::vector<std::unique_ptr<Party>> parties;
    struct Mail { EscrowRole from, to; EscrowMessage message; };
    std::deque<Mail> network;
    std::function<bool(Mail&)> filter; // false: the sender never sent this one
    int64_t now = 1790000100;

    explicit World(EscrowMode mode) {
        terms.order_id = "order-1";
        terms.mode = mode;
        terms.amount = amount;
        terms.buyer_id = "buyer-id"; terms.seller_id = "seller-id";
        terms.seller_payout = "seller-payout"; terms.buyer_refund = "buyer-refund";
        terms.created_at = 1790000000;
        if(mode == EscrowMode::TwoOfThree) {
            terms.arbiter_id = "arbiter-id"; terms.arbiter_fee_address = "arbiter-fees"; terms.arbiter_fee = escrow_fee(amount, 50);
        }
        for(EscrowRole role : { B, S, A }) {
            if(role == A && mode == EscrowMode::TwoOfTwo) continue;
            auto party = std::make_unique<Party>();
            party->role = role;
            party->id = role == B ? terms.buyer_id : role == S ? terms.seller_id : terms.arbiter_id;
            party->wallet = std::make_unique<StrictWallet>(chain, "k" + std::to_string(static_cast<int>(role)));
            open(*party);
            parties.push_back(std::move(party));
        }
    }
    Party& at(EscrowRole role) { for(auto& p : parties) if(p->role == role) return *p; throw std::logic_error("role"); }
    void open(Party& p) {
        Party * raw = &p;
        auto persist = [raw](const std::string& state) {
            if(raw->crash_on_persist) { raw->crash_on_persist = false; throw Crash(); }
            raw->disk = state;
        };
        auto clock = [this] { return now; };
        p.session = p.disk.empty() ? std::make_unique<EscrowSession>(terms, p.role, *p.wallet, persist, p.policy, clock)
            : EscrowSession::restore(p.disk, terms, p.role, *p.wallet, persist, p.policy, clock);
    }
    void restart(EscrowRole role) {
        Party& p = at(role);
        for(bool up = false; !up;) {
            p.session.reset();
            p.wallet->reload();
            try { open(p); up = true; } catch(const Crash&) {} // power loss while recovering
        }
        post(role, p.session->resend());
    }
    void post(EscrowRole from, const std::vector<EscrowMessage>& messages) {
        for(const auto& message : messages) for(auto& p : parties) if(p->role != from) network.push_back({ from, p->role, message });
    }
    void act(EscrowRole role, const std::function<std::vector<EscrowMessage>(EscrowSession&)>& call) {
        try { post(role, call(*at(role).session)); } catch(const Crash&) { restart(role); }
    }
    // For a participant with its own, dishonest client
    EscrowMessage forge(EscrowRole from, const std::string& type, uint32_t round, const std::string& payload) {
        return { 1, terms.order_id, escrow_terms_hash(terms), type, at(from).id, round, payload };
    }
    void pump() {
        for(int left = 10000; !network.empty() && left; --left) {
            Mail mail = network.front();
            network.pop_front();
            if(filter && !filter(mail)) continue;
            act(mail.to, [&](EscrowSession& s) { return s.on_message(mail.message, at(mail.from).id); });
        }
    }
    void start() { for(auto& p : parties) act(p->role, [](EscrowSession& s) { return s.start(); }); pump(); }
    void poll() { for(auto& p : parties) act(p->role, [](EscrowSession& s) { return s.poll(); }); pump(); }
    void resend() { for(auto& p : parties) act(p->role, [](EscrowSession& s) { return s.resend(); }); pump(); }
    void settle_down() { for(int i = 0; i < 5; ++i) { poll(); resend(); } }
    void fund(uint64_t value = amount) { chain.deposit(at(B).wallet->address(), value); poll(); }
    void release() { act(B, [](EscrowSession& s) { return s.approve_release(); }); pump(); }
    void refund() { act(S, [](EscrowSession& s) { return s.request_refund(); }); pump(); }
    EscrowStatus status(EscrowRole role) { return at(role).session->status(); }
};

static std::string error_of(const std::function<void()>& call) {
    try { call(); } catch(const std::exception& error) { return error.what(); }
    return "";
}

// The buyer keeps the refund transaction the seller signed, says no, and lets the seller ship.
static std::string keep_refund(World& w) {
    std::string kept;
    w.filter = [&](World::Mail& mail) {
        if(mail.to != B || mail.message.type != "refund.tx") return true;
        kept = json::parse(mail.message.payload).at("tx");
        return false;
    };
    w.refund();
    SAFE(!kept.empty());
    w.filter = nullptr;
    w.post(B, { w.forge(B, "refund.reject", 1, "{\"code\":\"cancelled\"}") });
    w.pump();
    return kept;
}
static void L01_signed_refund_stays_valid() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    const std::string kept = keep_refund(w);
    SAFE(w.status(S).phase != EscrowPhase::Funded); // the seller must not read this as "simply paid"
    w.at(B).wallet->submit(w.at(B).wallet->sign(kept).hex);
    if(w.chain.paid["buyer-refund"] > 0) std::printf("  the kept refund still pays the buyer %llu\n", static_cast<unsigned long long>(w.chain.paid["buyer-refund"]));
}
static void L02_partial_refund_then_top_up() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(amount / 10 * 9);
    keep_refund(w);
    w.fund(amount / 10);
    SAFE(w.status(S).phase != EscrowPhase::Funded);
}

static bool withheld(const World::Mail& mail) {
    return mail.from == A && mail.to == S && (mail.message.type == "setup.ready" || mail.message.type == "setup.ack");
}
static void L03_arbiter_withholds_ready() {
    World w(EscrowMode::TwoOfThree);
    w.filter = [](World::Mail& mail) { return !withheld(mail); };
    w.start();
    if(w.status(B).deposit_address.empty()) return; // the buyer was never told to pay: safe
    w.fund();
    error_of([&] { w.release(); });
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0); // buyer and seller agree, that has to be enough
}
static void L04_arbiter_conflict_after_buyer_paid() {
    World w(EscrowMode::TwoOfThree);
    w.filter = [](World::Mail& mail) { return !withheld(mail); };
    w.start();
    if(w.status(B).deposit_address.empty()) return;
    w.fund();
    w.network.push_back({ A, S, w.forge(A, "setup.address", 0, "escrow:other") });
    w.pump();
    error_of([&] { w.release(); });
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
}
// The arbiter hands everybody their own key exchange message back. wallet2 skips it, so buyer and
// seller silently build a 2-of-2 that the arbiter is not part of.
static void L05_echoed_key_exchange() {
    World w(EscrowMode::TwoOfThree);
    static const std::string mark = "forged:";
    w.filter = [&](World::Mail& mail) {
        EscrowMessage& m = mail.message;
        if(mail.from == A) { // only what the dishonest client sends
            if(m.payload.compare(0, mark.size(), mark) != 0) return false;
            m.payload.erase(0, mark.size());
            return true;
        }
        if(mail.to == A && m.type.compare(0, 6, "setup.") == 0) w.network.push_back({ A, mail.from, w.forge(A, m.type, m.round, mark + m.payload) });
        return mail.to != A;
    };
    w.start();
    SAFE(w.status(B).deposit_address.empty()); // no money into a wallet with a member missing
}
static void L06_submit_failed_and_wallet_unsynced() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    w.at(S).wallet->after_sign = [&] { w.chain.online = false; w.at(S).wallet->lagging = true; }; // the node goes away
    w.release();
    w.poll();
    SAFE(w.status(S).phase != EscrowPhase::Settled); // nothing was ever sent
    w.chain.online = true;
    w.at(S).wallet->lagging = false;
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
}
static void L07_payout_dropped_by_the_network() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(); w.release();
    SAFE(w.chain.paid["seller-payout"] > 0);
    // Reorg, or expired from the pool: the deposit is unspent again, the payout is gone
    w.chain.coins[w.at(B).wallet->address()] = { { amount, false } };
    w.chain.paid.clear();
    w.chain.relayed.clear();
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0 || w.status(S).phase != EscrowPhase::Settled);
}
static void L08_refund_leaves_the_surplus() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(2 * amount); // the buyer paid twice
    std::string answer;
    w.filter = [&](World::Mail& mail) { if(mail.from == B) answer = mail.message.type; return true; };
    // The seller's client offers to refund only the order amount
    const std::string info = w.at(S).wallet->export_info();
    w.network.push_back({ S, B, w.forge(S, "refund.open", 1, json { { "info", info }, { "total", amount }, { "seen", 0 } }.dump()) });
    w.pump();
    SAFE(!answer.empty() ? answer == "refund.reject" : w.status(B).needs_confirmation); // or the second deposit stays behind for good
}
static void L09_deposit_vanishes() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    SAFE(w.status(S).phase == EscrowPhase::Funded);
    w.chain.coins.clear(); // reorg, or the node lied
    w.poll();
    SAFE(w.status(S).phase == EscrowPhase::DepositMissing); // or the seller would ship
    SAFE(w.status(B).phase == EscrowPhase::DepositMissing); // or the buyer would be asked to pay again
    SAFE(w.status(S).actions.empty() && w.status(B).actions.empty());
}
static void L10_update_changes_the_defaults() {
    const char * names[] = { "lower arbiter_fee_bps", "arbiter_fee_always", "higher max_network_fee" };
    for(int change = 0; change < 3; ++change) {
        World w(EscrowMode::TwoOfThree);
        w.start(); w.fund();
        for(auto& p : w.parties) {
            if(change == 0) p->policy.arbiter_fee_bps = 25;
            if(change == 1) p->policy.arbiter_fee_always = false;
            if(change == 2) p->policy.max_network_fee = amount;
        }
        const std::string error = error_of([&] { for(auto& p : w.parties) { p->session.reset(); w.open(*p); } });
        if(!error.empty()) std::printf("  %s: restore() throws %s\n", names[change], error.c_str());
        SAFE(error.empty()); // money is inside, the order has to open
    }
}
static void L11_crash_after_make() {
    World w(EscrowMode::TwoOfTwo);
    // make() has stored the wallet, the session has not been written yet
    w.at(S).wallet->after_make = [&] { w.at(S).wallet->after_make = nullptr; w.at(S).crash_on_persist = true; };
    w.start();
    w.settle_down();
    // Nothing to lose yet: carrying on is best, stopping with "do not pay" is acceptable
    SAFE(!w.status(S).deposit_address.empty() || (w.status(S).phase == EscrowPhase::Halted && w.status(B).deposit_address.empty()));
}
static void L12_crash_after_sign() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    w.at(S).wallet->after_sign = [&] { w.at(S).wallet->after_sign = nullptr; w.at(S).crash_on_persist = true; };
    w.release();
    w.settle_down();
    // The signature is lost and its nonces are spent: the buyer has to learn that a new attempt is needed
    if(w.chain.paid["seller-payout"] == 0) SAFE(w.status(B).phase != EscrowPhase::Releasing);
    error_of([&] { w.release(); });
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0); // a second click must at least work
    SAFE(!w.chain.nonce_reused());
}
static void L13_address_shown_after_settlement() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(); w.release();
    SAFE(w.status(B).phase == EscrowPhase::Settled);
    SAFE(w.status(B).deposit_address.empty()); // a late payment could never be moved again
}
static void L14_ruled_winner_disappears() {
    World w(EscrowMode::TwoOfThree);
    w.start(); w.fund();
    w.act(B, [](EscrowSession& s) { return s.open_dispute("x"); });
    w.pump();
    w.filter = [](World::Mail& mail) { return !(mail.to == S && mail.message.type == "ruling.tx"); };
    w.act(A, [](EscrowSession& s) { return s.rule_dispute(S); });
    w.pump();
    w.filter = [](World::Mail& mail) { return mail.to != S; }; // the seller is gone for good
    w.now += 365 * 24 * 3600;
    error_of([&] { w.act(A, [](EscrowSession& s) { return s.cancel_attempt(); }); });
    const std::string error = error_of([&] { w.act(A, [](EscrowSession& s) { return s.rule_dispute(B); }); });
    if(!error.empty()) std::printf("  rule_dispute(buyer) a year later: %s\n", error.c_str());
    w.pump();
    w.poll();
    SAFE(w.chain.paid["buyer-refund"] > 0); // both payouts spend the same coins, only one can confirm
}
static bool says(const EscrowStatus& s, const char * text) { return s.text.find(text) != std::string::npos; }
static void L15_signed_refund_warning_gets_covered() {
    for(int next = 0; next < 2; ++next) {
        World w(EscrowMode::TwoOfThree);
        w.start(); w.fund();
        keep_refund(w);
        if(next == 0) { w.filter = [](World::Mail& mail) { return mail.message.type != "release.tx"; }; w.release(); } // "I am paying you now"
        else { w.act(B, [](EscrowSession& s) { return s.open_dispute("x"); }); w.pump(); }
        SAFE(says(w.status(S), "Do not ship"));
    }
}
static void L16_refund_beats_the_release() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    const std::string kept = keep_refund(w);
    const std::string refund = w.at(B).wallet->sign(kept).hex;
    w.at(S).wallet->after_sign = [&] { w.at(S).wallet->after_sign = nullptr; w.at(B).wallet->submit(refund); };
    w.release();
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] == 0 && w.status(S).phase != EscrowPhase::Settled);
    SAFE(says(w.status(S), "Do not ship")); // it is not "being sent", it can never be sent
}
static void L17_settled_before_it_is_confirmed() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(); w.release();
    SAFE(says(w.status(S), "confirm")); // only relayed so far
    SAFE(says(w.status(B), "recipient reports") && says(w.status(B), "does not track confirmations"));
    w.chain.confirmed = true;
    w.poll();
    SAFE(w.status(S).phase == EscrowPhase::Settled && !says(w.status(S), "confirm"));
    SAFE(says(w.status(S), "Settled on chain"));
    // A "done" message can arrive before a refund drops out of the pool.
    for(EscrowMode mode : { EscrowMode::TwoOfTwo, EscrowMode::TwoOfThree }) {
        World refund(mode);
        refund.start(); refund.fund(); refund.refund();
        refund.chain.coins[refund.at(B).wallet->address()] = { { amount, false } };
        refund.chain.paid.clear(); refund.chain.relayed.clear();
        refund.chain.min_fee = 2 * refund.chain.fee;
        refund.settle_down();
        SAFE(refund.chain.paid["buyer-refund"] == 0 && says(refund.status(B), "not been paid"));
        SAFE(says(refund.status(S), "recipient reports") && says(refund.status(S), "does not track confirmations"));
        if(mode == EscrowMode::TwoOfThree) SAFE(says(refund.status(A), "reported by the other participants"));
    }
}
static void L18_relayed_payout_is_replaced() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(); w.release();
    w.chain.coins.clear(); w.chain.paid.clear(); w.chain.relayed.clear(); // reorg, another payout took the coins
    w.settle_down();
    SAFE(w.status(S).phase != EscrowPhase::Settled);
    SAFE(w.status(S).actions.empty()); // rebroadcasting a completed attempt, nothing to cancel
}
static void L19_node_hiccup_loses_the_surplus() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(2 * amount); // paid twice by mistake
    w.at(B).wallet->fail_create = 1;
    w.release();
    error_of([&] { w.release(); }); // clicks again
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
    SAFE(w.chain.paid["buyer-refund"] == amount);
}
static void L20_dust_locks_the_ruling() {
    World w(EscrowMode::TwoOfThree);
    w.start(); w.fund();
    for(int i = 0; i < 150; ++i) w.chain.deposit(w.at(B).wallet->address(), 10000000); // 0.0015 XMR in 150 pieces, from the losing side
    w.poll();
    w.act(B, [](EscrowSession& s) { return s.open_dispute("x"); }); w.pump();
    w.act(A, [](EscrowSession& s) { return s.rule_dispute(B); }); w.pump(); w.settle_down();
    error_of([&] { w.act(A, LEAVE_SURPLUS(rule_dispute, B)); }); w.pump();
    if(w.status(B).needs_confirmation) w.act(B, [](EscrowSession& s) { return s.confirm_ruling(); });
    w.pump(); w.settle_down();
    SAFE(w.chain.paid["buyer-refund"] > 0);
}
static void L21_crash_after_create() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    w.at(B).wallet->after_create = [&] { w.at(B).wallet->after_create = nullptr; w.at(B).crash_on_persist = true; };
    w.release();
    w.settle_down();
    // Its nonces are spent, so this attempt can never finish and must not look alive
    if(w.chain.paid["seller-payout"] == 0) SAFE(w.status(B).phase != EscrowPhase::Releasing);
    error_of([&] { w.release(); });
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
    SAFE(!w.chain.nonce_reused());
}
static void L22_address_shown_when_paying_is_wrong() {
    { World w(EscrowMode::TwoOfTwo); w.start(); w.fund(amount / 2); SAFE(!w.status(B).deposit_address.empty()); keep_refund(w);
      SAFE(w.status(B).deposit_address.empty()); } // the signed refund does not cover a later top-up
    { World w(EscrowMode::TwoOfTwo); w.start(); w.fund(); SAFE(w.status(B).deposit_address.empty()); } // paid, do not pay twice
    { World w(EscrowMode::TwoOfTwo); w.start();
      w.network.push_back({ S, B, w.forge(S, "setup.address", 0, "escrow:other") }); w.pump();
      SAFE(w.status(B).deposit_address.empty()); } // the seller has named two addresses, nothing is paid yet
}
static void L23_network_fee_outgrows_the_old_limit() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    w.chain.fee = 6000000000; // above today's 0.005 XMR
    for(auto& p : w.parties) { p->policy.max_network_fee = 20000000000; p->session.reset(); w.open(*p); } // a later version allows more
    w.release();
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
}
// Nodes refuse a payout with a fee below their minimum, but wallet2 signs it without complaint.
static void fee_of(json& tx, uint64_t fee) {
    tx["outputs"][0][1] = tx["outputs"][0][1].get<uint64_t>() + tx["fee"].get<uint64_t>() - fee;
    tx["fee"] = fee;
}
static void L24_worthless_release_blocks_the_ruling() {
    World w(EscrowMode::TwoOfThree);
    w.start(); w.fund();
    w.chain.min_fee = 1000000;
    w.at(B).wallet->tamper = [](json& tx) { fee_of(tx, 1); }; // the buyer has the goods and "pays"
    w.release();
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] == 0 && !w.status(S).may_ship);
    w.act(S, [](EscrowSession& s) { return s.open_dispute("the release cannot be sent"); }); w.pump();
    w.act(A, [](EscrowSession& s) { return s.rule_dispute(S); }); w.pump();
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
    SAFE(w.chain.relayed.size() == 1 && !w.chain.nonce_reused());
}
static void L25_fee_rises_before_the_seller_is_back() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    w.filter = [](World::Mail& mail) { return mail.message.type != "release.tx"; };
    w.release();
    w.filter = nullptr;
    w.chain.min_fee = 2 * w.chain.fee; // weeks later
    w.resend();
    w.settle_down();
    SAFE(w.status(S).phase == EscrowPhase::Broadcasting && w.chain.paid.empty());
    w.chain.fee *= 3;
    w.act(S, [](EscrowSession& s) { return s.cancel_attempt(); }); w.pump();
    w.release();
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] == amount - w.chain.fee);
    SAFE(w.chain.relayed.size() == 1 && !w.chain.nonce_reused());
}
// The seller holds a good release while his node is away. Neither the buyer nor a ruling may take it from him.
static void L29_signed_release_cannot_be_replaced() {
    World w(EscrowMode::TwoOfThree);
    w.start(); w.fund();
    w.at(S).wallet->after_sign = [&] { w.chain.online = false; };
    w.release();
    w.settle_down();
    w.post(B, { w.forge(B, "release.open", 2, json { { "info", "k0=n999" }, { "total", amount }, { "seen", 0 } }.dump()) });
    w.pump();
    w.post(A, { w.forge(A, "ruling.open", 1, json { { "info", "k2=n998" }, { "total", amount }, { "winner", "seller" } }.dump()) });
    w.pump(); w.settle_down();
    SAFE(w.status(S).phase == EscrowPhase::Broadcasting);
    w.chain.online = true;
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] == amount - w.terms.arbiter_fee - w.chain.fee);
}
// A deposit needs 10 blocks before it can be spent. Settling earlier leaves it behind for good.
static void L26_settled_while_money_is_still_locked() {
    { World w(EscrowMode::TwoOfTwo); // paid twice, because the first payment stayed invisible for 20 minutes
      w.start(); w.fund();
      const std::string address = w.at(B).wallet->address();
      w.chain.locked[address] = amount;
      const std::string error = error_of([&] { w.release(); });
      w.settle_down();
      w.chain.unlock(address);
      w.poll();
      if(!error.empty()) { w.release(); w.settle_down(); }
      SAFE(w.chain.paid["seller-payout"] > 0 && w.chain.paid["buyer-refund"] == amount); }
    { World w(EscrowMode::TwoOfTwo); // paid in two parts, refunded in between
      w.start(); w.fund(amount / 2);
      const std::string address = w.at(B).wallet->address();
      w.chain.locked[address] = amount / 2;
      w.refund();
      w.settle_down();
      const bool asked = w.status(B).needs_confirmation;
      w.chain.unlock(address);
      w.poll();
      if(asked) { w.act(B, [](EscrowSession& s) { return s.cancel_attempt(); }); w.pump(); w.refund(); w.settle_down(); }
      SAFE(w.chain.paid["buyer-refund"] == amount - w.chain.fee); }
}
static void L27_crash_swallows_the_last_message() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    w.at(S).wallet->after_sign = [&] { w.chain.online = false; }; // so that the payout goes out during a later poll()
    w.release();
    w.chain.online = true;
    w.at(S).session->poll(); // the program ends before the order layer has stored the answer
    w.restart(S);
    w.pump();
    SAFE(w.chain.paid["seller-payout"] > 0);
    SAFE(w.status(B).phase == EscrowPhase::Settled);
}
// The seller signed a refund, then the buyer released instead. The buyer still completes the refund.
static void L28_settled_by_the_older_payout() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    const std::string kept = keep_refund(w);
    const std::string refund = w.at(B).wallet->sign(kept).hex;
    w.filter = [](World::Mail& mail) { return mail.message.type != "release.tx"; };
    w.release(); // the seller joins, the transaction never comes
    w.at(B).wallet->submit(refund);
    w.chain.confirmed = true;
    w.post(B, { w.forge(B, "refund.done", 1, "{\"txids\":[\"t\"]}") });
    w.pump(); w.poll();
    SAFE(w.status(S).outcome == "refund" && !w.status(S).may_ship);
    SAFE(w.status(S).finished); // or its wallet is polled for ever, and the seller reads "Paid out"
}
#ifdef OPEN_PROBLEMS
// Relayed, then dropped, and by now below the minimum fee
static void N01_dropped_payout_with_a_low_fee() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund(); w.release();
    w.chain.coins[w.at(B).wallet->address()] = { { amount, false } };
    w.chain.paid.clear(); w.chain.relayed.clear();
    w.chain.min_fee = 2 * w.chain.fee; w.chain.fee *= 3;
    w.settle_down();
    std::printf("  seller: %s\n", w.status(S).text.c_str());
    std::printf("  seller cancels: %s\n", error_of([&] { w.act(S, [](EscrowSession& s) { return s.cancel_attempt(); }); }).c_str());
    std::printf("  buyer releases again: %s\n", error_of([&] { w.release(); }).c_str());
    w.settle_down();
    SAFE(w.chain.paid["seller-payout"] > 0);
}
#endif
// "done" of the winner only counts when the money is gone. Before the deposit it always looks gone.
static void L30_early_done_silences_the_arbiter() {
    World w(EscrowMode::TwoOfThree);
    w.start();
    EscrowMessage lie { 1, "order-1", escrow_terms_hash(w.terms), "ruling.done", w.terms.seller_id, 1, json { { "txids", json::array({ std::string(64, 'a') }) } }.dump() };
    w.at(A).session->on_message(lie, w.terms.seller_id);
    SAFE(!w.status(A).finished);
    w.fund();
    SAFE(!w.status(A).finished);
}
// The same lie, told early, must not count later either: the wallet may see no money for a while (reorganization)
static void L31_claimed_ruling_while_the_deposit_is_away() {
    for(EscrowRole victim : { A, B }) {
        World w(EscrowMode::TwoOfThree);
        w.start();
        EscrowMessage lie { 1, "order-1", escrow_terms_hash(w.terms), "ruling.done", w.terms.seller_id, 1, json { { "txids", json::array({ std::string(64, 'a') }) } }.dump() };
        w.at(victim).session->on_message(lie, w.terms.seller_id);
        w.fund();
        const std::string address = w.at(B).wallet->address();
        const auto coins = w.chain.coins[address];
        w.chain.coins[address].clear();
        w.poll();
        SAFE(!w.status(victim).finished); // finished is final, the controller never opens the wallet again
        w.chain.coins[address] = coins;
        w.poll();
        SAFE(!w.status(victim).finished && w.status(victim).phase == EscrowPhase::Funded);
    }
}
// Controls: the honest paths have to work in this very setup, or the checks above mean nothing
static void C01_honest_paths() {
    for(EscrowMode mode : { EscrowMode::TwoOfTwo, EscrowMode::TwoOfThree }) {
        { World w(mode); w.start(); w.fund(); w.release(); w.settle_down();
          SAFE(w.chain.paid["seller-payout"] == amount - w.terms.arbiter_fee - w.chain.fee); SAFE(w.chain.paid["arbiter-fees"] == w.terms.arbiter_fee); SAFE(w.status(B).phase == EscrowPhase::Settled); SAFE(!w.chain.nonce_reused()); }
        { World w(mode); w.start(); w.fund(); w.refund(); w.settle_down();
          SAFE(w.chain.paid["buyer-refund"] == amount - w.terms.arbiter_fee - w.chain.fee); SAFE(w.chain.paid["arbiter-fees"] == w.terms.arbiter_fee); SAFE(w.status(S).phase == EscrowPhase::Settled); }
    }
    for(EscrowRole winner : { B, S }) {
        World w(EscrowMode::TwoOfThree);
        w.start(); w.fund();
        w.act(B, [](EscrowSession& s) { return s.open_dispute("x"); }); w.pump();
        w.act(A, [&](EscrowSession& s) { return s.rule_dispute(winner); }); w.pump(); w.settle_down();
        SAFE(w.chain.paid[winner == B ? "buyer-refund" : "seller-payout"] == amount - w.terms.arbiter_fee - w.chain.fee);
        SAFE(w.chain.paid["arbiter-fees"] == w.terms.arbiter_fee);
    }
}
#ifndef NO_LEAVE_SURPLUS
// Honest clients, careless users and a bad network: everybody clicks anything in any order. Afterwards
// buyer and seller agree, and the money has to come out, once, without ever reusing a nonce.
static void R01_random_orders_never_lock() {
    int settled = 0, runs = 6000;
    for(unsigned seed = 1; seed <= static_cast<unsigned>(runs) && !failed; ++seed) {
        std::mt19937 random(seed);
        auto dice = [&](unsigned n) { return random() % n; };
        World w(seed % 2 ? EscrowMode::TwoOfTwo : EscrowMode::TwoOfThree);
        w.start();
        const uint64_t paid = amount + (dice(3) ? 0 : dice(2) ? 500000 : amount / 7);
        w.fund(paid);
        bool refund_signed = false;
        auto lossy = [&](World::Mail& mail) {
            if(mail.from == S && mail.message.type == "refund.tx") refund_signed = true;
            return dice(4) != 0;
        };
        w.filter = lossy;
        for(int step = 0; step < 30; ++step) {
            Party& p = *w.parties[dice(static_cast<unsigned>(w.parties.size()))];
            error_of([&] { w.act(p.role, [&](EscrowSession& s) -> std::vector<EscrowMessage> {
                switch(dice(9)) {
                    case 0: return s.approve_release();
                    case 1: return s.request_refund();
                    case 2: return s.open_dispute("x");
                    case 3: return s.rule_dispute(dice(2) ? B : S);
                    case 4: return s.cancel_attempt();
                    case 5: return s.confirm_ruling();
                    case 6: return s.resend();
                    default: return s.poll();
                } }); });
            if(dice(8) == 0) p.crash_on_persist = true;
            if(dice(8) == 0) p.wallet->fail_create = 1;
            if(dice(12) == 0) w.restart(p.role);
            w.chain.online = dice(5) != 0;
            if(dice(2)) w.pump();
            if(refund_signed) SAFE(!w.status(S).may_ship);
        }
        w.chain.online = true;
        w.filter = [&](World::Mail& mail) { lossy(mail); return true; };
        for(auto& p : w.parties) { p->crash_on_persist = false; p->wallet->fail_create = 0; }
        auto over = [&] { return w.chain.balance(w.at(B).wallet->address()) < amount; };
        for(int turn = 0; turn < 12 && !over(); ++turn) {
            w.settle_down();
            if(over()) break;
            for(EscrowRole role : { B, S }) if(w.status(role).needs_confirmation) w.act(role, [](EscrowSession& s) { return s.confirm_ruling(); });
            w.pump();
            if(turn % 3 == 2) for(auto& p : w.parties) error_of([&] { w.act(p->role, [](EscrowSession& s) { return s.cancel_attempt(); }); });
            w.pump();
            error_of([&] { w.release(); });
        }
        w.settle_down();
        SAFE(over());
        SAFE(w.chain.relayed.size() == 1);
        SAFE(!w.chain.nonce_reused());
        uint64_t total = w.chain.fee + w.chain.balance(w.at(B).wallet->address());
        for(const auto& entry : w.chain.paid) total += entry.second;
        SAFE(total == paid && w.chain.balance(w.at(B).wallet->address()) < 1000000000); // nothing but dust stays behind
        // Whoever lost may have missed the last message, but has to know that the money is gone
        for(EscrowRole role : { B, S }) SAFE(w.status(role).phase == EscrowPhase::Settled || (w.status(role).phase == EscrowPhase::Ruling && w.status(role).balance < 1000000000) || says(w.status(role), "left the escrow"));
        if(failed) { std::printf("  seed %u\n", seed); for(auto& p : w.parties) std::printf("    %d %s [%s]\n", static_cast<int>(p->role), w.status(p->role).text.c_str(), w.status(p->role).last_error.c_str()); }
        settled++;
    }
    std::printf("  random orders played: %d\n", settled);
}
#endif
// A known limit rather than a bug: a session cannot tell an old backup from a normal restart.
// The backup dialog says never to put back an older copy. main() expects this one to be unsafe.
static void K01_old_backup_reuses_nonces() {
    World w(EscrowMode::TwoOfTwo);
    w.start(); w.fund();
    World::Mail tx { B, S, {} };
    w.filter = [&](World::Mail& mail) { if(mail.message.type != "release.tx") return true; tx = mail; return false; };
    w.release();
    w.filter = nullptr;
    Party& seller = w.at(S);
    const std::string session_backup = seller.disk; // session and wallet files copied here
    auto wallet_backup = std::make_unique<StrictWallet>(*seller.wallet);
    w.network.push_back(tx);
    w.pump();
    seller.session.reset();
    seller.wallet = std::move(wallet_backup);
    seller.disk = session_backup;
    w.open(seller);
    w.chain.coins[w.at(B).wallet->address()] = { { amount, false } };
    json other = json::parse(json::parse(tx.message.payload).at("tx").get<std::string>()); // same nonces, different fee
    other["fee"] = other["fee"].get<uint64_t>() + 1;
    other["outputs"][0][1] = other["outputs"][0][1].get<uint64_t>() - 1;
    tx.message.payload = json { { "tx", other.dump() } }.dump();
    w.network.push_back(tx);
    w.pump();
    SAFE(!w.chain.nonce_reused());
}

int main(int argc, char ** argv) {
    const struct { const char * name; void (*run)(); } cases[] = {
#define CASE(f) { #f, f }
        CASE(C01_honest_paths),
        CASE(L01_signed_refund_stays_valid), CASE(L02_partial_refund_then_top_up), CASE(L03_arbiter_withholds_ready),
        CASE(L04_arbiter_conflict_after_buyer_paid), CASE(L05_echoed_key_exchange), CASE(L06_submit_failed_and_wallet_unsynced),
        CASE(L07_payout_dropped_by_the_network), CASE(L08_refund_leaves_the_surplus), CASE(L09_deposit_vanishes),
        CASE(L10_update_changes_the_defaults), CASE(L11_crash_after_make), CASE(L12_crash_after_sign),
        CASE(L13_address_shown_after_settlement), CASE(L14_ruled_winner_disappears), CASE(L15_signed_refund_warning_gets_covered),
        CASE(L16_refund_beats_the_release), CASE(L17_settled_before_it_is_confirmed), CASE(L18_relayed_payout_is_replaced),
        CASE(L19_node_hiccup_loses_the_surplus), CASE(L20_dust_locks_the_ruling), CASE(L21_crash_after_create),
#ifndef NO_LEAVE_SURPLUS
        CASE(R01_random_orders_never_lock),
#endif
        CASE(L22_address_shown_when_paying_is_wrong), CASE(L23_network_fee_outgrows_the_old_limit), CASE(L24_worthless_release_blocks_the_ruling),
        CASE(L25_fee_rises_before_the_seller_is_back), CASE(L26_settled_while_money_is_still_locked), CASE(L27_crash_swallows_the_last_message),
        CASE(L28_settled_by_the_older_payout), CASE(L29_signed_release_cannot_be_replaced), CASE(L30_early_done_silences_the_arbiter),
        CASE(L31_claimed_ruling_while_the_deposit_is_away),
#ifdef OPEN_PROBLEMS
        CASE(N01_dropped_payout_with_a_low_fee),
#endif
        CASE(K01_old_backup_reuses_nonces),
    };
    int unsafe = 0;
    for(const auto& test : cases) {
        const bool known = test.run == K01_old_backup_reuses_nonces;
        bool broken = false;
        if(argc > 1 && std::strncmp(argv[1], test.name, std::strlen(argv[1])) != 0) continue;
        current = test.name;
        failed = false;
        try { test.run(); }
        catch(const std::exception& error) { broken = true; std::printf("  %s: unexpected exception %s\n", current, error.what()); }
        catch(const Crash&) { broken = true; std::printf("  %s: unexpected crash\n", current); }
        if(known && !broken) { // if it stops being true, the warnings have to change as well
            std::printf("%s %s\n", failed ? "KNOWN LIMIT, still as documented:" : "UNSAFE no longer as documented:", test.name);
            unsafe += !failed;
            continue;
        }
        std::printf("%s %s\n", failed || broken ? "UNSAFE" : "ok    ", test.name);
        unsafe += failed || broken;
    }
    std::printf("%d unsafe\n", unsafe);
    return unsafe ? 1 : 0;
}
