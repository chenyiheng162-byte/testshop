#include <atomic>
#include <chrono>
#include <future>
#include <iostream>
#include <memory>
#include <mutex>
#include <thread>
#include <vector>
#include "../../src/core/protocol/p2p/signed_text.hpp"
#include "../../src/core/tools/string.hpp"

#ifdef REAL_MONERO
#include <utils/monero_utils.h>
#include <wallet/monero_wallet_full.h>
#include <cryptonote_basic/account.h>
#include <common/base58.h>
#else
#include "fake_monero.hpp"
#endif

using namespace monero;
using nlohmann::json;
using neroshop::get_signed_text;
static std::atomic<int> creates{0};
static auto counted_create(monero_wallet_config& config, std::nullptr_t) {
    ++creates;
    return monero_wallet_full::create_wallet(config, nullptr);
}

namespace neroshop {
template <typename... Args> void log_error(const Args&...) {}
namespace before {
struct Node { bool verify(const std::string&) const; };
#include "before.inc"
}
struct Node { bool verify(const std::string&) const; };
#include "after.inc"
}

#ifdef REAL_MONERO
static auto signer(monero_network_type network) {
    monero_wallet_config config;
    config.m_path = "";
    config.m_password = "";
    config.m_network_type = network;
    return std::unique_ptr<monero_wallet_full>(monero_wallet_full::create_wallet(config, nullptr));
}

// SigV1 signed the message hash directly. Generate a genuine legacy signature.
static json legacy(json record) {
    cryptonote::account_base account;
    account.generate();
    record["seller_id"] = account.get_public_address_str(cryptonote::STAGENET);
    auto text = get_signed_text(record.dump());
    const auto& keys = account.get_keys();
    crypto::signature sig;
    crypto::generate_signature(crypto::cn_fast_hash(text.data(), text.size()),
        keys.m_account_address.m_spend_public_key, keys.m_spend_secret_key, sig);
    record["signature"] = "SigV1" + tools::base58::encode(
        std::string(reinterpret_cast<const char*>(&sig), sizeof(sig)));
    return record;
}
#endif

int main(int argc, char**) try {
    std::cout << std::unitbuf;
#ifdef REAL_MONERO
    auto alice = signer(monero_network_type::STAGENET);
    auto bob = signer(monero_network_type::STAGENET);
    auto mainnet = signer(monero_network_type::MAINNET);
    auto address = alice->get_primary_address();
    auto other = bob->get_primary_address();
    auto foreign = mainnet->get_primary_address();
    auto sign = [](const auto& text, const auto& wallet) {
        return wallet->sign_message(text, monero_message_signature_type::SIGN_WITH_SPEND_KEY, 0, 0);
    };
#else
    std::cout << "Test double only (no cryptography)\n";
    std::string alice = "alice", bob = "bob", mainnet = "main";
    auto address = alice, other = bob, foreign = mainnet;
    auto legacy = [&](json record) {
        record["signature"] = sign(get_signed_text(record.dump()), alice, "SigV1");
        return record;
    };
#endif
    json listing{{"metadata", "listing"}, {"id", "a"}, {"seller_id", address}, {"price", 10}};
    auto text = get_signed_text(listing.dump());
    auto sig = sign(text, alice);
    listing["signature"] = sig;
    auto valid = listing.dump();
    auto wrong_net = listing;
    wrong_net["seller_id"] = foreign;
    wrong_net["signature"] = sign(get_signed_text(wrong_net.dump()), mainnet);
    auto changed = [&](const std::string& field, const json& value) {
        auto copy = listing;
        copy[field] = value;
        return copy.dump();
    };

    neroshop::Node node;
    int failures = 0;
    auto check = [&](bool ok, const char* label) {
        if (!ok) { std::cerr << "FAILED: " << label << '\n'; ++failures; }
    };
    auto compare = [&](const char* name, const std::string& value, int expected) {
        bool old = false;
        int previous = creates;
        // Treat exceptions from the original as rejection. The new method must not throw.
        try { old = neroshop::before::Node{}.verify(value); } catch (...) {}
        [[maybe_unused]] int old_creates = creates.exchange(previous) - previous;
#ifndef REAL_MONERO
        int before_calls = calls;
#endif
        bool now = node.verify(value);
#ifndef REAL_MONERO
        check(calls - before_calls == old_creates, "same prechecks");
#endif
        std::cout << name << '\t' << old << '\t' << now << '\n';
        check((expected < 0 || old == expected) && now == old, name);
    };

#ifndef REAL_MONERO
    if (argc > 1) {
        fail_create = true;
        check(!node.verify(valid), "first creation threw");
        fail_create = false;
        return_null = true;
        check(!node.verify(valid), "null wallet");
        return_null = false;
        check(node.verify(valid) && node.verify(valid) && creates == 3, "retry and reuse");
        std::cout << "Creation attempts (throw, null, success, reuse): " << creates << '\n';
        return failures != 0;
    }
#endif

    // Start together, before any successful initialization.
    std::promise<void> start;
    auto ready = start.get_future().share();
    std::vector<std::future<bool>> workers;
    for (int i = 0; i < 8; ++i) {
        workers.push_back(std::async(std::launch::async, [&] {
            ready.wait();
            return neroshop::Node{}.verify(valid);
        }));
    }
    start.set_value();
    for (auto& worker : workers) check(worker.get(), "concurrent verification");
    std::cout << "Wallet creations for 8 concurrent calls: " << creates << '\n';
    check(creates == 1, "one wallet across callers");

    std::cout << "case\tbefore\tafter\n";
    compare("valid", valid, true);
    compare("price changed", changed("price", 11), false);
    compare("different signer", changed("signature", sign(text, bob)), false);
    compare("address changed", changed("seller_id", other), false);
    compare("bad prefix", changed("signature", "Bad" + sig.substr(3)), false);
    compare("bad encoding", changed("signature", "SigV2" + std::string(88, '!')), false);
    compare("truncated", changed("signature", sig.substr(0, 92)), false);
    compare("empty signature", changed("signature", ""), false);
    compare("not a string", changed("signature", 0), false);
    auto missing = listing;
    missing.erase("signature");
    compare("missing signature", missing.dump(), false);
    compare("empty address", changed("seller_id", ""), false);
    compare("wrong network", wrong_net.dump(), false);
    compare("ID only", changed("signature", sign("a", alice)), false);
    compare("SigV1", legacy(listing).dump(), -1); // Follow the pinned library's legacy policy.
    for (std::string type : {"user", "seller_rating", "product_rating"}) {
        json record{{"metadata", type}};
        if (type == "user") record["monero_address"] = address;
        else record.update({{"rater_id", address}, {"comments", "good"}});
        record["signature"] = sign(get_signed_text(record.dump()), alice);
        compare(type.c_str(), record.dump(), true);
        record["signature"] = sign(type == "user" ? address : "good", alice);
        compare(("old " + type).c_str(), record.dump(), false);
    }
    compare("message", R"({"metadata":"message"})", true);
    compare("order", R"({"metadata":"order"})", true);
    compare("empty input", "", false);
    json nested = 1;
    for (int i = 0; i < 20; ++i) nested = json::array({nested});
    compare("too deep", changed("nested", nested), false);
    check(creates == 1, "reuse after invalid records");
    [[maybe_unused]] auto start_time = std::chrono::steady_clock::now();
    for (int i = 0; i < 1000; ++i) check(node.verify(valid), "warm verification");
    [[maybe_unused]] auto elapsed = std::chrono::steady_clock::now() - start_time;
    std::cout << "Wallet creations after 1000 warm calls: " << creates << '\n';
    check(creates == 1, "one wallet for 1000 calls");
#ifdef REAL_MONERO
    std::cout << "Warm mean (ms): " << std::chrono::duration<double, std::milli>(elapsed).count() / 1000 << '\n';
#else
    check(overlaps == 0, "serialized wallet access");
    fail_verify = true;
    check(!node.verify(valid), "verification exception");
    fail_verify = false;
    check(node.verify(valid), "recover after verification exception");
    check(!node.verify(changed("seller_id", "throw")), "address exception");
    closed = 0;
    monero_network_type::STAGENET = monero_network_type::MAINNET;
    fail_create = true;
    check(!node.verify(wrong_net.dump()), "creation exception");
    fail_create = false;
    check(node.verify(wrong_net.dump()) && !node.verify(valid), "retry on new network");
    monero_network_type::STAGENET = 1;
    check(node.verify(valid) && creates == 4 && closed == 2, "switch back");
#endif
    return failures != 0;
} catch (...) {
    std::cerr << "FAILED: exception escaped Node::verify or test setup\n";
    return 1;
}
