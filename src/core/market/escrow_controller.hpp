#pragma once

// Connects orders to escrow sessions: negotiates the terms, verifies and routes
// messages, and persists everything before anything is sent. Experimental.

#include "escrow_envelope.hpp"
#include "escrow_session.hpp"
#include "escrow_session_port.hpp"

#include <sqlite3.h>

#include <map>
#include <optional>

namespace neroshop {

class EscrowIdentity { // the logged in user
public:
    virtual ~EscrowIdentity() = default;
    virtual std::string id() const = 0; // Monero primary address
    virtual std::string sign(const std::string& text) = 0;
    virtual bool verify(const std::string& text, const std::string& address, const std::string& signature) = 0;
    virtual std::string public_key() const = 0;
    virtual std::string private_key() const = 0;
    virtual std::string payout_address() = 0; // where this user wants to be paid or refunded
};

struct EscrowOrderInfo { std::string customer_id, seller_id; uint64_t total = 0; }; // piconero

class EscrowTransport { // the DHT
public:
    virtual ~EscrowTransport() = default;
    virtual bool publish(const std::string& value) = 0;
    virtual std::vector<std::string> mailbox_keys(const std::string& mailbox) = 0; // local lookup, no network
    virtual std::string get(const std::string& key) = 0; // network; empty if it could not be read
    virtual std::string key_for(const std::string& value) = 0; // the DHT key publish() uses
    virtual std::vector<EscrowOrderInfo> lookup_order(const std::string& order_id) = 0; // every record with this id
    virtual std::string lookup_public_key(const std::string& user_id) = 0; // NOT authenticated
    virtual std::string now() = 0;
    virtual std::string expiration() = 0;
};

struct EscrowArbiter { std::string id, fee_address; uint64_t fee_basis_points = 50; };

struct EscrowRecord {
    EscrowTerms terms;
    EscrowRole role = EscrowRole::Buyer;
    std::string stage; // offered, waiting, active, declined
    EscrowSessionStatus status;
    std::string error;
    bool finished = false; // declined, stopped or paid out: not polled any more
};

using EscrowClock = std::function<int64_t()>; // seconds

struct EscrowLimits {
    int64_t round_budget = 20;                       // seconds of network calls per poll()
    int64_t message_ttl = 31 * 24 * 60 * 60;         // local bookkeeping older than this is dropped
    int64_t republish = 60, republish_max = 6 * 3600; // until the recipient acknowledges
    EscrowPolicy policy;                             // must be the one of the session factory
};

// Not thread safe: everything belongs to one thread (see EscrowWorker)
class EscrowController {
public:
    EscrowController(sqlite3 * database, EscrowIdentity& identity, EscrowTransport& transport,
        EscrowSessionFactory factory, bool enabled, const EscrowArbiter& trusted_arbiter = {},
        EscrowClock clock = {}, const EscrowLimits& limits = {});

    bool available() const; // switched on and a session implementation is linked in

    // All actions return an empty string on success, otherwise the reason
    std::string offer(const std::string& order_id, uint64_t amount, EscrowMode mode,
        const std::string& seller_id, const EscrowArbiter& arbiter, int64_t created_at); // buyer
    std::string accept(const std::string& order_id);  // seller, then arbiter for 2-of-3
    std::string decline(const std::string& order_id); // seller or arbiter, before accepting
    std::string approve_release(const std::string& order_id);
    std::string request_refund(const std::string& order_id);
    std::string open_dispute(const std::string& order_id);
    std::string rule_dispute(const std::string& order_id, EscrowRole winner); // arbiter
    std::string confirm_ruling(const std::string& order_id);
    std::string cancel_attempt(const std::string& order_id);
    // Secret: only ever show it to the user. Not stored, not logged.
    std::string backup_seed(const std::string& order_id, std::string& seed);
    // Sends what is due and reads new messages. False if the network or a wallet failed.
    bool poll(const std::function<bool()>& interrupted = {});
    bool has_ongoing(); // anything that is still waiting for somebody

    std::vector<EscrowRecord> list();
    std::optional<EscrowRecord> find(const std::string& order_id);
private:
    struct Row;
    std::optional<Row> load(const std::string& order_id);
    std::vector<std::string> order_ids();
    void save(const Row& row);
    void queue(const Row& row, const EscrowMessage& message, const std::string& only_recipient = "");
    void acknowledge(const Row& row, const std::string& sender, const std::string& digest);
    bool flush(const std::function<bool()>& interrupted = {});
    bool fetch(const std::function<bool()>& interrupted);
    void try_flush();
    void set_error(const std::string& order_id, const std::string& error);
    void finish(const std::vector<std::string>& keys); // handled: never read these again
    bool receive(const EscrowEnvelope& envelope, const std::vector<std::string>& keys); // false: try again later
    bool receive_offer(const EscrowEnvelope& envelope);
    bool receive_accept(const EscrowEnvelope& envelope);
    bool receive_join(const EscrowEnvelope& envelope);
    EscrowSessionPort& session(const Row& row);
    // Calls into the session outside of any transaction (it stores its own state), then
    // stores the messages it wants to send together with the new status
    void drive(const std::string& order_id, const std::function<std::vector<EscrowMessage>(EscrowSessionPort&)>& action,
        const std::vector<std::string>& seen = {}, const std::function<void()>& also = {});
    void activate_if_ready(Row& row); // negotiation is complete once everybody's key is known
    void start_session(const std::string& order_id);
    std::string act(const std::string& order_id, const std::function<std::vector<EscrowMessage>(EscrowSessionPort&)>& action);
    bool transaction(const std::function<void()>& work, std::string * error = nullptr);
    void execute(const std::string& sql, const std::vector<std::string>& args = {});
    std::vector<std::vector<std::string>> query(const std::string& sql, const std::vector<std::string>& args = {});

    sqlite3 * database;
    EscrowIdentity& identity;
    EscrowTransport& transport;
    EscrowSessionFactory factory;
    bool enabled;
    EscrowArbiter trusted;
    EscrowClock clock;
    EscrowLimits limits;
    int64_t deadline = 0;
    std::map<std::string, std::pair<int64_t, int64_t>> missing; // key -> (retry at, delay)
    std::map<std::string, std::unique_ptr<EscrowSessionPort>> sessions;
};

}
