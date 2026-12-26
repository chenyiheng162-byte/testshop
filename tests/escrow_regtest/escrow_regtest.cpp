// Regtest experiment for multisig escrow (2-of-2 and 2-of-3) on the pinned monero-cpp.
//
//   escrow_regtest <scenario> <daemon rpc uri> <empty work directory>
//
// Each scenario makes its own throw-away wallets on a private "monerod --regtest --offline".
// It never touches mainnet, stagenet or testnet. Nothing here is linked into neroshop.
// A failed check throws, so the exit code is 0 only if every check of the scenario passed.

#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <iterator>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#include "daemon/monero_daemon_rpc.h"
#include "payout_policy.hpp"
#include "wallet/monero_wallet_full.h"

namespace fs = std::filesystem;
using escrow_regtest::arbiter_fee_for;
using escrow_regtest::check_payout;
using escrow_regtest::payout_terms;

namespace {

constexpr auto NETWORK = monero::monero_network_type::MAINNET; // regtest uses mainnet address prefixes
constexpr uint64_t FUNDED = 2000000000000ULL;                  // 2 regtest XMR
constexpr uint64_t MAX_NETWORK_FEE = 20000000000ULL;           // 0.02 regtest XMR
const std::vector<std::string> ROLES = {"buyer", "seller", "arbiter"};
enum { BUYER = 0, SELLER = 1, ARBITER = 2 };

int checks = 0;

void check(bool ok, const std::string& what) {
    if (!ok) throw std::runtime_error("CHECK FAILED: " + what);
    ++checks;
    std::cout << "  ok: " << what << std::endl;
}

// Runs an action that has to fail and returns its error text.
std::string must_throw(const std::string& what, const std::function<void()>& action) {
    std::string error;
    bool threw = false;
    try { action(); } catch (const std::exception& e) { threw = true; error = e.what(); }
    check(threw, what + (threw ? " [" + error + "]" : ""));
    return error;
}

void note(const std::string& text) { std::cout << "  note: " << text << std::endl; }

using wallet_ptr = std::unique_ptr<monero::monero_wallet_full>;

struct party {
    std::string role, path, password;
    wallet_ptr escrow;    // this party's share of the multisig wallet
    wallet_ptr personal;  // where this party is paid
    std::string payout_address() const { return personal->get_primary_address(); }
};

struct lab {
    std::string uri;
    fs::path dir;
    std::unique_ptr<monero::monero_daemon_rpc> daemon;
    wallet_ptr miner;

    wallet_ptr create(const std::string& path, const std::string& password, const std::string& multisig_seed = "") const {
        monero::monero_wallet_config config;
        config.m_path = path;
        config.m_password = password;
        config.m_network_type = NETWORK;
        config.m_regtest = true;
        config.m_server = std::make_shared<monero::monero_rpc_connection>(uri);
        if (!multisig_seed.empty()) {
            config.m_seed = multisig_seed;
            config.m_is_multisig = true;
            config.m_restore_height = static_cast<uint64_t>(0);
        }
        return wallet_ptr(monero::monero_wallet_full::create_wallet(config));
    }

    wallet_ptr open(const std::string& path, const std::string& password) const {
        wallet_ptr wallet(monero::monero_wallet_full::open_wallet(path, password, NETWORK, true));
        wallet->set_daemon_connection(uri);
        return wallet;
    }

    // Like a program exit and a new start: nothing survives except the wallet files.
    void restart(party& p) const {
        p.escrow->close(true);
        p.escrow.reset();
        p.escrow = open(p.path, p.password);
    }

    void mine(uint64_t blocks) const {
        const std::string address = miner->get_primary_address();
        while (blocks > 0) {
            const uint64_t step = blocks < 10 ? blocks : 10;
            daemon->generate_blocks(address, step);
            blocks -= step;
        }
    }

    void start() {
        daemon = std::make_unique<monero::monero_daemon_rpc>(uri);
        check(daemon->is_connected(), "regtest daemon answers");
        check(daemon->get_height() < 1000, "daemon has a short private chain");
        miner = create((dir / "miner").string(), "miner");
        mine(130); // 60 blocks to unlock a coinbase output, and enough outputs for the rings
        // The wallet remembers the height of the daemon for 30 seconds. It was created at
        // height 1, where sync() silently does nothing, so connect again to forget that.
        miner->set_daemon_connection(uri);
        const auto synced = miner->sync();
        check(synced.m_num_blocks_fetched >= 130, "miner has read the private chain");
        check(miner->get_unlocked_balance() > 2 * FUNDED, "miner has spendable coins");
    }
};

std::vector<party> make_parties(const lab& l, int n, const std::string& prefix = "") {
    std::vector<party> parties(n);
    for (int i = 0; i < n; ++i) {
        party& p = parties[i];
        p.role = ROLES[i];
        p.path = (l.dir / (prefix + p.role + "-escrow")).string();
        p.password = "pw-" + p.role;
        p.escrow = l.create(p.path, p.password);
        p.personal = l.create((l.dir / (prefix + p.role + "-personal")).string(), "personal");
    }
    return parties;
}

std::vector<std::string> peers_of(const std::vector<std::string>& messages, int self) {
    std::vector<std::string> peers;
    for (int i = 0; i < static_cast<int>(messages.size()); ++i) if (i != self) peers.push_back(messages[i]);
    return peers;
}

// The message of a finished round cannot be asked for again, so it is written to disk
// before anybody else gets to see it. neroshop would keep this in its database.
void outbox_put(const party& p, int round, const std::string& message) {
    std::ofstream out(p.path + ".outbox." + std::to_string(round), std::ios::binary | std::ios::trunc);
    out << message;
    out.flush();
    if (!out) throw std::runtime_error("could not write the outbox");
}
std::string outbox_get(const party& p, int round) {
    std::ifstream in(p.path + ".outbox." + std::to_string(round), std::ios::binary);
    std::string message((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    if (message.empty()) throw std::runtime_error("nothing in the outbox");
    return message;
}
std::vector<std::string> collect(const std::vector<party>& parties, int round) {
    std::vector<std::string> messages;
    for (const party& p : parties) messages.push_back(outbox_get(p, round));
    std::cout << "  size: setup round " << round << " message " << messages[0].size() << " bytes" << std::endl;
    return messages;
}

// A wallet given too few "prepare" messages makes a smaller group without complaint.
bool group_is(const party& p, int threshold, int participants) {
    const auto info = p.escrow->get_multisig_info();
    return info.m_is_multisig && static_cast<int>(info.m_threshold) == threshold
        && static_cast<int>(info.m_num_participants) == participants;
}

// Runs the whole setup. after_round is called when all parties finished a round.
std::string setup(std::vector<party>& parties, int threshold, const std::function<void(int)>& after_round = nullptr) {
    const int n = static_cast<int>(parties.size());
    int round = 0;
    for (party& p : parties) outbox_put(p, round, p.escrow->prepare_multisig());
    if (after_round) after_round(round);

    std::vector<std::string> messages = collect(parties, round++);
    for (int i = 0; i < n; ++i) {
        outbox_put(parties[i], round, parties[i].escrow->make_multisig(peers_of(messages, i), threshold, parties[i].password));
        check(group_is(parties[i], threshold, n), parties[i].role + " joined the right size of group");
    }
    if (after_round) after_round(round);

    std::vector<std::string> addresses(n);
    for (int exchange = 0; exchange < n - threshold + 1; ++exchange) {
        messages = collect(parties, round++);
        for (int i = 0; i < n; ++i) {
            const auto result = parties[i].escrow->exchange_multisig_keys(peers_of(messages, i), parties[i].password);
            if (result.m_multisig_hex && !result.m_multisig_hex->empty()) outbox_put(parties[i], round, *result.m_multisig_hex);
            addresses[i] = result.m_address ? *result.m_address : "";
        }
        if (after_round) after_round(round);
    }
    for (int i = 0; i < n; ++i) {
        check(parties[i].escrow->get_multisig_info().m_is_ready, parties[i].role + " finished the setup");
        check(!addresses[i].empty() && addresses[i] == addresses[0], parties[i].role + " has the common address");
        check(parties[i].escrow->get_primary_address() == addresses[0], parties[i].role + " wallet shows the common address");
    }
    return addresses[0];
}

void fund(lab& l, std::vector<party>& parties, const std::string& address) {
    l.miner->sync();
    monero::monero_tx_config config;
    config.m_account_index = 0;
    config.m_address = address;
    config.m_amount = FUNDED;
    config.m_relay = true;
    l.miner->create_tx(config);
    l.mine(11); // a normal output is spendable after 10 blocks
    for (party& p : parties) {
        p.escrow->sync();
        check(p.escrow->get_balance() == FUNDED, p.role + " sees the exact funded amount");
        check(p.escrow->get_unlocked_balance() == FUNDED, p.role + " sees it unlocked");
    }
}

// One export and one import per signer. Needed again before every new signing attempt.
void exchange_nonces(std::vector<party>& parties, const std::vector<int>& signers) {
    std::vector<std::string> exports;
    for (int i : signers) {
        parties[i].escrow->sync();
        exports.push_back(parties[i].escrow->export_multisig_hex());
        parties[i].escrow->save();
    }
    std::cout << "  size: signing info " << exports[0].size() << " bytes" << std::endl;
    for (int k = 0; k < static_cast<int>(signers.size()); ++k) {
        parties[signers[k]].escrow->sync(); // monero issue 6850: sync before import
        parties[signers[k]].escrow->import_multisig_hex(peers_of(exports, k));
    }
}

using outputs = std::vector<std::pair<std::string, uint64_t>>;

// The network fee comes out of the first output, so the outputs can add up to all funds.
std::string propose(party& p, const outputs& outs) {
    monero::monero_tx_config config;
    config.m_account_index = 0;
    config.m_relay = false;
    config.m_subtract_fee_from = {0};
    for (const auto& out : outs) config.m_destinations.push_back(std::make_shared<monero::monero_destination>(out.first, out.second));
    const auto tx = p.escrow->create_tx(config);
    if (!tx->m_tx_set || !tx->m_tx_set->m_multisig_tx_hex || tx->m_tx_set->m_multisig_tx_hex->empty()) throw std::runtime_error("no multisig tx was made");
    std::cout << "  size: payout transaction " << tx->m_tx_set->m_multisig_tx_hex->size() << " bytes" << std::endl;
    return *tx->m_tx_set->m_multisig_tx_hex;
}

monero::monero_tx_set describe(party& p, const std::string& hex) {
    monero::monero_tx_set request;
    request.m_multisig_tx_hex = hex;
    return p.escrow->describe_tx_set(request);
}

std::string refusal(party& p, const std::string& hex, const payout_terms& terms) {
    try { return check_payout(describe(p, hex), terms); }
    catch (const std::exception& e) { return std::string("unreadable: ") + e.what(); }
}

std::string sign(party& p, const std::string& hex) {
    const auto result = p.escrow->sign_multisig_tx_hex(hex);
    if (!result.m_signed_multisig_tx_hex || result.m_signed_multisig_tx_hex->empty()) throw std::runtime_error("no signed tx");
    return *result.m_signed_multisig_tx_hex;
}

payout_terms terms_for(const std::vector<party>& parties, int payee) {
    payout_terms t;
    t.amount = FUNDED;
    t.escrow = parties[payee].escrow->get_primary_address();
    t.payee = parties[payee].payout_address();
    t.max_network_fee = MAX_NETWORK_FEE;
    if (parties.size() == 3) {
        t.arbiter = parties[ARBITER].payout_address();
        t.arbiter_fee = arbiter_fee_for(FUNDED);
    }
    return t;
}

outputs honest_outputs(const payout_terms& t) {
    outputs outs = {{t.payee, t.amount - t.arbiter_fee}};
    if (!t.arbiter.empty()) outs.push_back({t.arbiter, t.arbiter_fee});
    return outs;
}

uint64_t personal_balance(party& p) {
    p.personal->sync();
    return p.personal->get_balance();
}

void check_nobody_was_paid(const lab& l, std::vector<party>& parties) {
    check(l.daemon->get_tx_pool().empty(), "nothing is waiting in the transaction pool");
    l.mine(2);
    for (party& p : parties) check(personal_balance(p) == 0, p.role + " received nothing");
}

// submit, mine and compare every balance to the piconero
void submit_and_check(const lab& l, std::vector<party>& parties, party& submitter, const std::string& signed_hex, const payout_terms& t, uint64_t left_over = 0) {
    const uint64_t network_fee = *describe(submitter, signed_hex).m_txs[0]->m_fee;
    const auto hashes = submitter.escrow->submit_multisig_tx_hex(signed_hex);
    check(hashes.size() == 1, "one transaction was sent");
    l.mine(11);
    for (party& p : parties) {
        const std::string address = p.payout_address();
        const uint64_t expected = address == t.payee ? t.amount - t.arbiter_fee - network_fee
                                : address == t.arbiter ? t.arbiter_fee : 0;
        check(personal_balance(p) == expected, p.role + " received exactly " + std::to_string(expected) + " piconero");
    }
    submitter.escrow->sync();
    check(submitter.escrow->get_balance() == left_over, "the escrow wallet holds " + std::to_string(left_over) + " piconero");
    note("network fee " + std::to_string(network_fee) + " piconero");
}

void settle(const lab& l, std::vector<party>& parties, int proposer, int cosigner, int payee, uint64_t left_over = 0) {
    const payout_terms t = terms_for(parties, payee);
    exchange_nonces(parties, {proposer, cosigner});
    const std::string half = propose(parties[proposer], honest_outputs(t));
    check(refusal(parties[cosigner], half, t).empty(), parties[cosigner].role + " accepts the agreed payout");
    const std::string full = sign(parties[cosigner], half);
    check(refusal(parties[proposer], full, t).empty(), "the co-signed payout is still the agreed one");
    submit_and_check(l, parties, parties[proposer], full, t, left_over);
}

// ---------------------------------------------------------------- scenarios

void happy(lab& l, int n) {
    auto parties = make_parties(l, n);
    fund(l, parties, setup(parties, 2));
    settle(l, parties, BUYER, SELLER, SELLER);
}

// 2-of-3 with one party gone for good after the funding.
void dispute(lab& l) {
    {
        std::cout << " refund: buyer and arbiter, seller is silent" << std::endl;
        auto parties = make_parties(l, 3, "refund-");
        fund(l, parties, setup(parties, 2));
        settle(l, parties, ARBITER, BUYER, BUYER);
    }
    {
        std::cout << " release: seller and arbiter, buyer is silent" << std::endl;
        auto parties = make_parties(l, 3, "release-");
        fund(l, parties, setup(parties, 2));
        settle(l, parties, SELLER, ARBITER, SELLER);
    }
}

void short_signers(lab& l, int n) {
    auto parties = make_parties(l, n);
    fund(l, parties, setup(parties, 2));
    const payout_terms t = terms_for(parties, BUYER);
    must_throw("one party alone cannot make a payout", [&] { propose(parties[BUYER], honest_outputs(t)); });

    exchange_nonces(parties, {BUYER, SELLER});
    const std::string half = propose(parties[BUYER], honest_outputs(t));
    for (party& p : parties) must_throw(p.role + " cannot send a payout with one signature", [&] { p.escrow->submit_multisig_tx_hex(half); });
    must_throw("the same party cannot sign twice", [&] { sign(parties[BUYER], half); });
    check_nobody_was_paid(l, parties);

    settle(l, parties, BUYER, SELLER, SELLER); // the failed attempts did not lock the funds
}

void tamper(lab& l) {
    auto parties = make_parties(l, 3);
    fund(l, parties, setup(parties, 2));
    const payout_terms t = terms_for(parties, SELLER);
    const std::string stranger = l.miner->get_primary_address();
    const uint64_t fee = t.arbiter_fee, rest = FUNDED - fee;

    struct attempt { std::string what; outputs outs; std::string reason; };
    const std::vector<attempt> attempts = {
        {"payee address replaced", {{stranger, rest}, {t.arbiter, fee}}, "pays an address that was not agreed"},
        {"arbiter address replaced", {{t.payee, rest}, {stranger, fee}}, "pays an address that was not agreed"},
        {"money moved from payee to arbiter", {{t.payee, rest - 9 * fee}, {t.arbiter, 10 * fee}}, "pays a different amount than agreed"},
        {"third output added", {{t.payee, rest - fee}, {t.arbiter, fee}, {stranger, fee}}, ""},
        {"arbiter output dropped", {{t.payee, FUNDED}}, ""},
        {"arbiter fee left in the escrow", {{t.payee, rest}}, "an agreed output is missing"},
        {"half of the money left behind", {{t.payee, rest / 2}, {t.arbiter, fee}}, "pays a different amount than agreed"},
    };
    for (const attempt& a : attempts) {
        exchange_nonces(parties, {BUYER, SELLER}); // each proposal uses up the nonces of the proposer
        const std::string reason = refusal(parties[SELLER], propose(parties[BUYER], a.outs), t);
        check(!reason.empty() && reason.rfind("unreadable", 0) != 0, a.what + ": refused before signing [" + reason + "]");
        if (!a.reason.empty()) check(reason == a.reason, a.what + ": for the right reason");
    }

    exchange_nonces(parties, {BUYER, SELLER});
    const std::string good = propose(parties[BUYER], honest_outputs(t));
    check(refusal(parties[SELLER], good, t).empty(), "control: the honest proposal is accepted");
    payout_terms strict = t;
    strict.max_network_fee = *describe(parties[SELLER], good).m_txs[0]->m_fee - 1;
    check(refusal(parties[SELLER], good, strict) == "network fee outside the agreed limit", "network fee above the limit: refused");
    payout_terms other = t;
    other.amount += 1;
    check(!refusal(parties[SELLER], good, other).empty(), "agreed amount differs by one piconero: refused");
    std::string damaged = good;
    char& digit = damaged[damaged.size() / 2];
    digit = digit == '0' ? '1' : '0';
    check(!refusal(parties[SELLER], damaged, t).empty(), "one changed hex digit: refused");
    check(!refusal(parties[SELLER], good.substr(0, good.size() / 2), t).empty(), "cut-off message: refused");
    check_nobody_was_paid(l, parties);

    settle(l, parties, BUYER, SELLER, SELLER);
}

// Anybody who knows the escrow address can pay into it. That must not block the payout.
void extra_deposit(lab& l) {
    auto parties = make_parties(l, 3);
    const std::string address = setup(parties, 2);
    fund(l, parties, address);
    const uint64_t extra = 10000000000ULL; // 0.01 regtest XMR
    monero::monero_tx_config config;
    config.m_account_index = 0;
    config.m_address = address;
    config.m_amount = extra;
    config.m_relay = true;
    l.mine(20); // far enough from the first deposit for the wallet to combine both
    l.miner->sync();
    l.miner->create_tx(config);
    l.mine(11);

    const payout_terms t = terms_for(parties, SELLER);
    exchange_nonces(parties, {BUYER, SELLER});
    const std::string half = propose(parties[BUYER], honest_outputs(t));
    const auto set = describe(parties[SELLER], half);
    check(*set.m_txs[0]->m_input_sum == FUNDED + extra, "the wallet spends the extra deposit as well");
    check(check_payout(set, t).empty(), "the agreed payout is still accepted");
    payout_terms elsewhere = t;
    elsewhere.escrow = l.miner->get_primary_address();
    check(check_payout(set, elsewhere) == "change does not return to the escrow", "change to any other address: refused");
    submit_and_check(l, parties, parties[SELLER], sign(parties[SELLER], half), t, extra);
}

// A co-signed payout stays valid until its inputs are spent. A later agreement does not undo it.
void old_payout(lab& l) {
    auto parties = make_parties(l, 3);
    fund(l, parties, setup(parties, 2));
    const payout_terms release = terms_for(parties, SELLER), refund = terms_for(parties, BUYER);
    exchange_nonces(parties, {BUYER, SELLER});
    const std::string old = sign(parties[SELLER], propose(parties[BUYER], honest_outputs(release)));
    exchange_nonces(parties, {BUYER, ARBITER});
    const std::string later = sign(parties[ARBITER], propose(parties[BUYER], honest_outputs(refund)));
    submit_and_check(l, parties, parties[SELLER], old, release);
    must_throw("the later refund comes too late", [&] { parties[ARBITER].escrow->submit_multisig_tx_hex(later); });
}

// Negative control for "tamper": without the check, the wallet signs a changed address.
void blind_sign(lab& l) {
    auto parties = make_parties(l, 2);
    fund(l, parties, setup(parties, 2));
    exchange_nonces(parties, {BUYER, SELLER});
    // the seller expects to be paid, the buyer pays himself, the seller signs without looking
    const std::string half = propose(parties[BUYER], {{parties[BUYER].payout_address(), FUNDED}});
    check(!refusal(parties[SELLER], half, terms_for(parties, SELLER)).empty(), "the check would have refused this");
    const std::string full = sign(parties[SELLER], half);
    parties[BUYER].escrow->submit_multisig_tx_hex(full);
    l.mine(11);
    check(personal_balance(parties[SELLER]) == 0, "the seller lost everything");
    check(personal_balance(parties[BUYER]) > 0, "the buyer took it back");
}

void copy_wallet(const std::string& from, const std::string& to) {
    for (const std::string suffix : {"", ".keys"}) fs::copy_file(from + suffix, to + suffix, fs::copy_options::overwrite_existing);
}

void restart(lab& l, int n) {
    auto parties = make_parties(l, n);
    const std::string address = setup(parties, 2, [&](int round) {
        for (party& p : parties) l.restart(p);
        note("all parties restarted after setup round " + std::to_string(round));
        if (round != 1) return;

        // The buyer finishes the next round and dies before anything else is saved. It goes
        // back to the copy made before the round and does the round again.
        party& p = parties[BUYER];
        std::vector<std::string> messages;
        for (const party& each : parties) messages.push_back(outbox_get(each, 1));
        p.escrow->close(true);
        p.escrow.reset();
        copy_wallet(p.path, p.path + ".before");
        p.escrow = l.open(p.path, p.password);
        p.escrow->exchange_multisig_keys(peers_of(messages, BUYER), p.password); // result is lost
        p.escrow->close(false);
        p.escrow.reset();
        // Tried on a copy, because a failed open keeps the file locked until the program ends.
        copy_wallet(p.path, p.path + ".crashed");
        try { l.open(p.path + ".crashed", p.password); note("the wallet files open after the crash"); }
        catch (const std::exception& e) { note(std::string("the wallet files do not open after the crash: ") + e.what()); }
        copy_wallet(p.path + ".before", p.path);
        p.escrow = l.open(p.path, p.password);
        check(!p.escrow->get_multisig_info().m_is_ready, "the buyer is back before the lost round");
    });
    fund(l, parties, address);

    const payout_terms t = terms_for(parties, SELLER);
    exchange_nonces(parties, {BUYER, SELLER});
    for (party& p : parties) l.restart(p);
    const std::string half = propose(parties[BUYER], honest_outputs(t));
    for (party& p : parties) l.restart(p);
    check(refusal(parties[SELLER], half, t).empty(), "the proposal is still good after a restart");
    const std::string full = sign(parties[SELLER], half);
    for (party& p : parties) l.restart(p);
    submit_and_check(l, parties, parties[SELLER], full, t);
}

// Someone does not answer, or not everybody's message has arrived yet.
void silent_party(lab& l) {
    auto parties = make_parties(l, 3);
    std::vector<std::string> first;
    for (party& p : parties) first.push_back(p.escrow->prepare_multisig());

    auto lone = make_parties(l, 1, "early-");
    lone[0].escrow->prepare_multisig();
    bool accepted = true;
    try { lone[0].escrow->make_multisig({first[SELLER]}, 2, lone[0].password); } catch (const std::exception& e) { accepted = false; note(e.what()); }
    check(!accepted || !group_is(lone[0], 2, 3), "a missing message is noticed by checking the group size");
    if (accepted) note("make_multisig made a group of " + std::to_string(lone[0].escrow->get_multisig_info().m_num_participants) + " instead of 3 without an error");

    std::vector<std::string> second;
    for (int i = 0; i < 3; ++i) second.push_back(parties[i].escrow->make_multisig(peers_of(first, i), 2, parties[i].password));
    must_throw("the next round refuses to run without the arbiter", [&] { parties[BUYER].escrow->exchange_multisig_keys({second[SELLER]}, parties[BUYER].password); });
    check(!parties[BUYER].escrow->get_multisig_info().m_is_ready, "no address before everybody has answered");

    // the late message arrives
    std::vector<std::string> third;
    for (int i = 0; i < 3; ++i) third.push_back(*parties[i].escrow->exchange_multisig_keys(peers_of(second, i), parties[i].password).m_multisig_hex);
    std::string address;
    for (int i = 0; i < 3; ++i) {
        const auto result = parties[i].escrow->exchange_multisig_keys(peers_of(third, i), parties[i].password);
        check(result.m_address && !result.m_address->empty() && (address.empty() || address == *result.m_address), parties[i].role + " finished after the delay");
        address = *result.m_address;
    }
    fund(l, parties, address);
    settle(l, parties, BUYER, SELLER, SELLER);
}

// A second export makes a payout that is already under way worthless.
void stale_export(lab& l) {
    auto parties = make_parties(l, 2);
    fund(l, parties, setup(parties, 2));
    exchange_nonces(parties, {BUYER, SELLER});
    const std::string half = propose(parties[BUYER], honest_outputs(terms_for(parties, SELLER)));
    parties[SELLER].escrow->export_multisig_hex(); // e.g. a retry after a time-out
    must_throw("the old proposal cannot be finished", [&] { parties[SELLER].escrow->submit_multisig_tx_hex(sign(parties[SELLER], half)); });
    check_nobody_was_paid(l, parties);
    settle(l, parties, BUYER, SELLER, SELLER);
}

// The buyer loses the wallet files and only has the multisig seed.
void seed_restore(lab& l) {
    auto parties = make_parties(l, 2);
    const std::string address = setup(parties, 2);
    fund(l, parties, address);
    party& p = parties[BUYER];
    const std::string seed = p.escrow->get_seed();
    p.escrow->close(false);
    p.escrow.reset();
    for (const std::string suffix : {"", ".keys"}) fs::remove(p.path + suffix);
    p.path += "-restored";
    p.escrow = l.create(p.path, p.password, seed);
    p.escrow->sync();
    check(p.escrow->get_primary_address() == address, "the seed gives the same escrow address");
    check(p.escrow->get_balance() == FUNDED, "the restored wallet sees the funds");
    settle(l, parties, BUYER, SELLER, SELLER);
}

std::string slurp(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    return std::string((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
}

// Serializing the keys checks the password against the open wallet and changes nothing.
bool password_matches(const monero::monero_wallet_full& wallet, const std::string& password) {
    try { wallet.get_keys_file_buffer(epee::wipeable_string(password), false); return true; }
    catch (const std::exception&) { return false; }
}

// One setup step that cannot damage the wallet. monero-cpp opens wallets "unattended", so
// make_multisig and exchange_multisig_keys only notice a wrong password when they write the
// keys file, after they have changed the wallet in memory. So check the password first, and
// throw away a step that fails: close without saving and go back to the copy made before it.
// Only for the setup: never put an old wallet back once the escrow may have been paid.
using setup_call = std::function<std::string(monero::monero_wallet_full&, const std::string&)>;
std::string setup_step(const lab& l, party& p, const std::string& password, const setup_call& step) {
    if (!password_matches(*p.escrow, password)) throw std::runtime_error("wrong password");
    p.escrow->save();
    copy_wallet(p.path, p.path + ".before");
    try { return step(*p.escrow, password); }
    catch (...) {
        p.escrow->close(false);
        p.escrow.reset();
        copy_wallet(p.path + ".before", p.path);
        p.escrow = l.open(p.path, p.password);
        throw;
    }
}

// A typo must not cost the wallet: at open, and in every round of the setup.
void wrong_password(lab& l) {
    auto parties = make_parties(l, 3);
    std::vector<std::string> messages;
    for (party& p : parties) messages.push_back(p.escrow->prepare_multisig());
    party& p = parties[BUYER];
    p.escrow->save();

    p.escrow->close(false);
    p.escrow.reset();
    must_throw("the wallet does not open with a typo", [&] { l.open(p.path, "a typo"); });
    p.escrow = l.open(p.path, p.password);
    check(password_matches(*p.escrow, p.password) && !password_matches(*p.escrow, "a typo"), "the password can be checked on the open wallet");

    // What monero does on its own: the call fails, but the wallet in memory is already changed.
    const std::string keys = slurp(p.path + ".keys"), cache = slurp(p.path);
    must_throw("make_multisig fails with a typo", [&] { p.escrow->make_multisig(peers_of(messages, BUYER), 2, "a typo"); });
    check(p.escrow->get_multisig_info().m_is_multisig, "although the wallet in memory is multisig by now");
    check(slurp(p.path + ".keys") == keys && slurp(p.path) == cache, "nothing has been written");
    // Saving that half changed wallet is what breaks it: the cache no longer fits the keys.
    p.escrow->close(true);
    p.escrow.reset();
    check(slurp(p.path + ".keys") == keys, "saving does not touch the keys file");
    copy_wallet(p.path, p.path + ".damaged"); // a failed open of this kind keeps the file locked
    must_throw("the saved wallet does not open with the right password", [&] { l.open(p.path + ".damaged", p.password); });
    fs::remove(p.path); // only the cache; nothing is paid in yet
    p.escrow = l.open(p.path, p.password);
    check(!p.escrow->get_multisig_info().m_is_multisig, "without that cache it opens as it was before the call");

    // The safe way, through the whole 2-of-3 setup.
    must_throw("a typo is refused before monero sees it", [&] {
        setup_step(l, p, "a typo", [&](monero::monero_wallet_full& w, const std::string& password) {
            return w.make_multisig(peers_of(messages, BUYER), 2, password);
        });
    });
    check(!p.escrow->get_multisig_info().m_is_multisig, "and the wallet is untouched");
    for (int round = 0; round < 3; ++round) { // make, then two key exchanges
        std::vector<std::string> next(3);
        for (int i = 0; i < 3; ++i) {
            party& each = parties[i];
            const std::vector<std::string> peers = peers_of(messages, i);
            const setup_call step = [&](monero::monero_wallet_full& w, const std::string& password) {
                if (round == 0) return w.make_multisig(peers, 2, password);
                const auto result = w.exchange_multisig_keys(peers, password);
                return result.m_multisig_hex ? std::string(*result.m_multisig_hex) : std::string();
            };
            if (i == BUYER) { // a step that fails after monero has changed the wallet
                const auto before = each.escrow->get_multisig_info();
                const std::string address = each.escrow->get_primary_address();
                must_throw("round " + std::to_string(round) + " fails half way", [&] {
                    setup_step(l, each, each.password, [&](monero::monero_wallet_full& w, const std::string&) { return step(w, "a typo"); });
                });
                const auto after = each.escrow->get_multisig_info();
                check(after.m_is_multisig == before.m_is_multisig && after.m_is_ready == before.m_is_ready
                    && each.escrow->get_primary_address() == address, "and is undone");
            }
            next[i] = setup_step(l, each, each.password, step);
        }
        messages = next;
    }
    const std::string address = p.escrow->get_primary_address();
    for (party& each : parties) {
        each.escrow->save();
        l.restart(each);
        check(group_is(each, 2, 3) && each.escrow->get_multisig_info().m_is_ready && each.escrow->get_primary_address() == address,
            each.role + " finished the setup with the common address");
    }
    fund(l, parties, address);
    settle(l, parties, BUYER, SELLER, SELLER);
}

} // namespace

int main(int argc, char** argv) {
    const std::map<std::string, std::function<void(lab&)>> scenarios = {
        {"happy_2of2", [](lab& l) { happy(l, 2); }},
        {"happy_2of3", [](lab& l) { happy(l, 3); }},
        {"dispute_2of3", dispute},
        {"short_signers_2of2", [](lab& l) { short_signers(l, 2); }},
        {"short_signers_2of3", [](lab& l) { short_signers(l, 3); }},
        {"tamper_2of3", tamper},
        {"extra_deposit_2of3", extra_deposit},
        {"old_payout_2of3", old_payout},
        {"blind_sign_2of2", blind_sign},
        {"restart_2of2", [](lab& l) { restart(l, 2); }},
        {"restart_2of3", [](lab& l) { restart(l, 3); }},
        {"silent_party_2of3", silent_party},
        {"stale_export_2of2", stale_export},
        {"seed_restore_2of2", seed_restore},
        {"wrong_password", wrong_password},
    };
    const auto chosen = argc == 4 ? scenarios.find(argv[1]) : scenarios.end();
    if (chosen == scenarios.end()) {
        std::cerr << "usage: escrow_regtest <scenario> <daemon rpc uri> <empty work directory>\nscenarios:";
        for (const auto& s : scenarios) std::cerr << " " << s.first;
        std::cerr << std::endl;
        return 2;
    }
    try {
        lab l;
        l.uri = argv[2];
        l.dir = argv[3];
        fs::create_directories(l.dir);
        if (!fs::is_empty(l.dir)) throw std::runtime_error("the work directory is not empty");
        std::cout << "SCENARIO " << chosen->first << std::endl;
        l.start();
        chosen->second(l);
        std::cout << "RESULT " << chosen->first << " PASS (" << checks << " checks)" << std::endl;
        return 0;
    } catch (const std::exception& e) {
        std::cout << "RESULT " << chosen->first << " FAIL after " << checks << " checks: " << e.what() << std::endl;
        return 1;
    }
}
