#pragma once

#ifndef DIRECT_PAYMENT_HPP_NEROSHOP
#define DIRECT_PAYMENT_HPP_NEROSHOP

// A new subaddress for every order that is paid directly. Only the seller's wallet can make one, so the
// buyer cannot know it when the order is placed: the seller's program makes it when it sees the order and
// sends it to the buyer through the DHT, signed with the seller's spend key and encrypted for the buyer.

#include "escrow_controller.hpp" // EscrowIdentity, EscrowTransport
#include "order_inbox.hpp"

#include <sqlite3.h>

#include <atomic>
#include <condition_variable>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <thread>

namespace neroshop {

class PaymentWallet {
public:
    struct Address { std::string address; uint32_t index = 0; };
    struct Received { uint64_t total = 0, confirmed = 0; }; // piconero
    virtual ~PaymentWallet() = default;
    virtual Address new_address(const std::string& label) = 0;
    virtual Received received(uint32_t index) = 0;
    virtual bool is_address(const std::string& address) = 0; // of the network of this wallet
    // Writes the wallet file. A wallet that forgets how many addresses it has made does not see
    // a payment to one that is far ahead
    virtual void save() = 0;
};

struct DirectPaymentState {
    std::string address;                    // empty until the seller has sent one
    uint64_t received = 0, confirmed = 0;   // only known to the seller
};

// The key is the order id and the id of the buyer. An order id alone can be used again by anybody
using DirectPaymentStates = std::map<std::pair<std::string, std::string>, DirectPaymentState>;

// True for the orders this is about: signed by the buyer, paid directly and placed by a version that waits
// for the seller's address. Older orders are paid to the seller's main address, maybe already
bool wants_payment_address(const nlohmann::json& order);

// Used by one thread only
class DirectPayments {
public:
    using Clock = std::function<int64_t()>; // seconds
    // `order_keys` returns the DHT keys of the orders that name the user. `database` must outlive this
    DirectPayments(sqlite3 * database, EscrowIdentity& identity, EscrowTransport& transport, PaymentWallet& wallet,
        std::function<std::vector<std::string>()> order_keys, Clock clock);
    // An own purchase that waits for the address of this seller
    void watch(const std::string& order_id, const std::string& seller_id);
    // Makes and sends addresses for new sales, looks for the addresses of watched purchases and
    // checks what has arrived. `interrupted` is asked before every network or wallet call
    void poll(const std::function<bool()>& interrupted = [] { return false; });
    DirectPaymentStates states() const;
private:
    void poll_sales(const std::function<bool()>& interrupted);
    void poll_purchases(const std::function<bool()>& interrupted);
    std::vector<std::vector<std::string>> query(const std::string& sql, const std::vector<std::string>& args = {}) const;
    std::string record(const std::string& order_id, const std::string& buyer_id, const std::string& address);

    sqlite3 * database;
    EscrowIdentity& identity;
    EscrowTransport& transport;
    PaymentWallet& wallet;
    std::function<std::vector<std::string>()> order_keys;
    Clock clock;
    OrderInbox orders, answers;
    std::map<std::string, std::string> watched; // order id -> seller id
    std::map<std::string, nlohmann::json> opened; // DHT key -> what was in it for us
};

// Runs DirectPayments on its own thread, so that the window never waits for the network
class DirectPaymentWorker {
public:
    struct Session { // owns what DirectPayments only refers to
        virtual ~Session() = default;
        virtual DirectPayments& payments() = 0;
    };
    using Build = std::function<std::unique_ptr<Session>()>; // both run on the worker thread
    DirectPaymentWorker(Build build, std::function<void()> changed, std::chrono::milliseconds interval = std::chrono::seconds(20));
    ~DirectPaymentWorker(); // finishes the call in progress, then joins
    void watch(const std::string& order_id, const std::string& seller_id);
    DirectPaymentStates states() const;
private:
    void run();

    Build build;
    std::function<void()> changed;
    std::chrono::milliseconds interval;
    mutable std::mutex mutex;
    std::condition_variable wake;
    std::map<std::string, std::string> watched;
    DirectPaymentStates current;
    bool new_watch = false;
    std::atomic<bool> stopping{false};
    std::thread thread; // last member: starts when everything else exists
};

}
#endif
