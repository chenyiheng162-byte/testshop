#include "direct_payment.hpp"

#include "escrow_envelope.hpp" // escrow_seal(), escrow_open()
#include "order_seal.hpp"

#include <stdexcept>

namespace neroshop {

namespace {

// Kept apart from the mailboxes of chat and escrow
std::string payment_mailbox(const std::string& user_id) { return "payment:" + user_id; }

std::string signed_part(nlohmann::json answer) {
    answer.erase("signature");
    return "neroshop:payment_address:1\n" + answer.dump(); // object keys are sorted, so this is stable
}

constexpr int64_t REPUBLISH = 6 * 3600, RETRY = 60, RENEW = 20 * 24 * 3600; // the record expires after 30 days
constexpr size_t NEW_PER_POLL = 10;

}

bool wants_payment_address(const nlohmann::json& order) {
    return order.is_object() && order.value("payment_option", nlohmann::json()) == "Finalize"
        && order.value("payment_address", nlohmann::json()) == "subaddress";
}

DirectPayments::DirectPayments(sqlite3 * database, EscrowIdentity& identity, EscrowTransport& transport, PaymentWallet& wallet,
    std::function<std::vector<std::string>()> order_keys, Clock clock)
    : database(database), identity(identity), transport(transport), wallet(wallet), order_keys(std::move(order_keys)), clock(std::move(clock)) {
    query("CREATE TABLE IF NOT EXISTS sale(user_id TEXT NOT NULL, order_id TEXT NOT NULL, buyer_id TEXT NOT NULL,"
        " address TEXT NOT NULL, address_index TEXT NOT NULL, total TEXT NOT NULL, value TEXT NOT NULL DEFAULT '',"
        " made_at INTEGER NOT NULL DEFAULT 0, sent_at INTEGER NOT NULL DEFAULT 0, tried_at INTEGER NOT NULL DEFAULT 0,"
        " received TEXT NOT NULL DEFAULT '0', confirmed TEXT NOT NULL DEFAULT '0',"
        " PRIMARY KEY(user_id, order_id, buyer_id), UNIQUE(user_id, address));");
    query("CREATE TABLE IF NOT EXISTS purchase(user_id TEXT NOT NULL, order_id TEXT NOT NULL, seller_id TEXT NOT NULL,"
        " address TEXT NOT NULL, PRIMARY KEY(user_id, order_id));");
}

std::vector<std::vector<std::string>> DirectPayments::query(const std::string& sql, const std::vector<std::string>& args) const {
    sqlite3_stmt * statement = nullptr;
    std::vector<std::vector<std::string>> rows;
    int code = sqlite3_prepare_v2(database, sql.c_str(), -1, &statement, nullptr);
    for(size_t i = 0; code == SQLITE_OK && i < args.size(); i++)
        code = sqlite3_bind_text(statement, i + 1, args[i].data(), args[i].size(), SQLITE_TRANSIENT);
    while(code == SQLITE_OK || code == SQLITE_ROW) {
        code = sqlite3_step(statement);
        if(code != SQLITE_ROW) break;
        std::vector<std::string> row;
        for(int i = 0; i < sqlite3_column_count(statement); i++) {
            const auto text = reinterpret_cast<const char *>(sqlite3_column_text(statement, i));
            row.emplace_back(text ? text : "");
        }
        rows.push_back(std::move(row));
    }
    sqlite3_finalize(statement);
    if(code != SQLITE_DONE) throw std::runtime_error("cannot use the database of direct payments");
    return rows;
}

void DirectPayments::watch(const std::string& order_id, const std::string& seller_id) { watched[order_id] = seller_id; }

// The DHT value for the buyer. Empty if it cannot be made now
std::string DirectPayments::record(const std::string& order_id, const std::string& buyer_id, const std::string& address) {
    const std::string public_key = transport.lookup_public_key(buyer_id);
    if(public_key.empty()) return "";
    nlohmann::json answer = { {"order_id", order_id}, {"buyer_id", buyer_id}, {"seller_id", identity.id()}, {"address", address} };
    const std::string signature = identity.sign(signed_part(answer));
    if(signature.empty()) return "";
    answer["signature"] = signature;
    const std::string mailbox = payment_mailbox(buyer_id);
    return nlohmann::json{ {"metadata", "message"}, {"sender_id", ""}, {"signature", ""}, {"recipient_id", mailbox},
        {"content", escrow_seal(public_key, mailbox, answer.dump())},
        {"timestamp", transport.now()}, {"expiration_date", transport.expiration()} }.dump();
}

void DirectPayments::poll_sales(const std::function<bool()>& interrupted) {
    const std::string user_id = identity.id();
    if(interrupted()) return;
    size_t made = 0;
    const auto get = [&](const std::string& key) { return interrupted() ? std::string() : transport.get(key); };
    for(const auto& [key, value] : orders.collect(order_keys(), get, std::chrono::seconds(10))) {
        if(interrupted()) return;
        const auto order = nlohmann::json::parse(value, nullptr, false);
        try {
            if(!order_seal::is_shallow(order, 8) || !wants_payment_address(order)) continue;
            const std::string order_id = order.at("id").get<std::string>(), buyer_id = order.at("customer_id").get<std::string>();
            if(buyer_id == user_id || order.at("items").empty()) continue;
            bool mine = true;
            for(const auto& item : order.at("items")) mine = mine && item.at("seller_id") == user_id;
            if(!mine || !query("SELECT 1 FROM sale WHERE user_id = ?1 AND order_id = ?2 AND buyer_id = ?3;", { user_id, order_id, buyer_id }).empty()) continue;
            const auto verify = [&](const std::string& text, const std::string& address, const std::string& signature) {
                return identity.verify(text, address, signature);
            };
            if(made >= NEW_PER_POLL || order_seal::check(order, verify) != order_seal::Status::Signed) continue;
            const std::string total = std::to_string(order.at("total_piconero").get<uint64_t>());
            // A wallet that was closed without saving, or restored from its seed, hands out used indexes again
            PaymentWallet::Address next;
            for(int i = 0; i < 1000; i++) {
                next = wallet.new_address("neroshop order " + order_id);
                if(query("SELECT 1 FROM sale WHERE user_id = ?1 AND address = ?2;", { user_id, next.address }).empty()) break;
            }
            // Saved before it is sent, so that the order keeps this address after a restart
            query("INSERT INTO sale(user_id, order_id, buyer_id, address, address_index, total) VALUES(?1, ?2, ?3, ?4, ?5, ?6);",
                { user_id, order_id, buyer_id, next.address, std::to_string(next.index), total });
            try {
                wallet.save();
            } catch(const std::exception&) {} // a wallet without a file
            made++;
        } catch(const std::exception&) {} // malformed order, or the wallet cannot make an address now
    }

    const int64_t now = clock();
    for(const auto& row : query("SELECT order_id, buyer_id, address, address_index, total, value, made_at, sent_at, tried_at, received, confirmed"
                                " FROM sale WHERE user_id = ?1;", { user_id })) {
        if(interrupted()) return;
        const std::string& order_id = row[0], buyer_id = row[1];
        PaymentWallet::Received received { std::stoull(row[9]), std::stoull(row[10]) };
        try {
            received = wallet.received(static_cast<uint32_t>(std::stoul(row[3])));
        } catch(const std::exception&) {} // no connection to a node: the address is sent all the same
        query("UPDATE sale SET received = ?4, confirmed = ?5 WHERE user_id = ?1 AND order_id = ?2 AND buyer_id = ?3;",
            { user_id, order_id, buyer_id, std::to_string(received.total), std::to_string(received.confirmed) });
        if(received.total >= std::stoull(row[4])) continue; // the buyer has the address
        std::string value = row[5];
        const int64_t made_at = std::stoll(row[6]), sent_at = std::stoll(row[7]), tried_at = std::stoll(row[8]);
        const bool renew = value.empty() || now - made_at >= RENEW;
        // Sent again from time to time, since nodes come and go
        if((!renew && sent_at && now - sent_at < REPUBLISH) || (tried_at && now - tried_at < RETRY)) continue;
        query("UPDATE sale SET tried_at = ?4 WHERE user_id = ?1 AND order_id = ?2 AND buyer_id = ?3;",
            { user_id, order_id, buyer_id, std::to_string(now) });
        if(renew) {
            value = record(order_id, buyer_id, row[2]);
            if(value.empty()) continue;
            query("UPDATE sale SET value = ?4, made_at = ?5, sent_at = 0 WHERE user_id = ?1 AND order_id = ?2 AND buyer_id = ?3;",
                { user_id, order_id, buyer_id, value, std::to_string(now) });
        }
        if(transport.publish(value)) query("UPDATE sale SET sent_at = ?4 WHERE user_id = ?1 AND order_id = ?2 AND buyer_id = ?3;",
            { user_id, order_id, buyer_id, std::to_string(now) });
    }
}

void DirectPayments::poll_purchases(const std::function<bool()>& interrupted) {
    const std::string user_id = identity.id(), mailbox = payment_mailbox(user_id);
    std::map<std::string, std::string> waiting = watched;
    for(const auto& row : query("SELECT order_id FROM purchase WHERE user_id = ?1;", { user_id })) waiting.erase(row[0]);
    if(waiting.empty() || interrupted()) return;
    const auto get = [&](const std::string& key) { return interrupted() ? std::string() : transport.get(key); };
    for(const auto& [key, value] : answers.collect(transport.mailbox_keys(mailbox), get, std::chrono::seconds(10))) {
        if(interrupted()) return;
        try {
            auto found = opened.find(key);
            if(found == opened.end()) { // anybody can write to the mailbox, decrypt each only once
                const auto outer = nlohmann::json::parse(value, nullptr, false);
                nlohmann::json answer;
                if(outer.is_object() && outer.value("recipient_id", nlohmann::json()) == mailbox && outer.contains("content") && outer["content"].is_string()) {
                    const auto text = escrow_open(identity.private_key(), mailbox, outer["content"].get<std::string>());
                    if(text) answer = nlohmann::json::parse(*text, nullptr, false);
                }
                if(opened.size() > 5000) opened.clear();
                found = opened.emplace(key, std::move(answer)).first;
            }
            const nlohmann::json& answer = found->second;
            if(!answer.is_object() || !order_seal::is_shallow(answer, 2)) continue;
            const std::string order_id = answer.at("order_id").get<std::string>();
            const auto order = waiting.find(order_id);
            if(order == waiting.end() || answer.at("seller_id") != order->second || answer.at("buyer_id") != user_id) continue;
            const std::string address = answer.at("address").get<std::string>();
            if(!wallet.is_address(address) || !identity.verify(signed_part(answer), order->second, answer.at("signature").get<std::string>())) continue;
            // The first one stays: the buyer must never see the address of an order change
            query("INSERT OR IGNORE INTO purchase(user_id, order_id, seller_id, address) VALUES(?1, ?2, ?3, ?4);",
                { user_id, order_id, order->second, address });
            waiting.erase(order);
        } catch(const nlohmann::json::exception&) {} // somebody else's text
    }
}

void DirectPayments::poll(const std::function<bool()>& interrupted) {
    poll_purchases(interrupted);
    poll_sales(interrupted);
}

DirectPaymentStates DirectPayments::states() const {
    DirectPaymentStates states;
    const std::string user_id = identity.id();
    for(const auto& row : query("SELECT order_id, buyer_id, address, received, confirmed FROM sale WHERE user_id = ?1;", { user_id }))
        states[{ row[0], row[1] }] = { row[2], std::stoull(row[3]), std::stoull(row[4]) };
    for(const auto& row : query("SELECT order_id, address FROM purchase WHERE user_id = ?1;", { user_id }))
        states[{ row[0], user_id }] = { row[1], 0, 0 };
    return states;
}

DirectPaymentWorker::DirectPaymentWorker(Build build, std::function<void()> changed, std::chrono::milliseconds interval)
    : build(std::move(build)), changed(std::move(changed)), interval(interval), thread([this] { run(); }) {}

DirectPaymentWorker::~DirectPaymentWorker() {
    {
        std::lock_guard<std::mutex> lock(mutex);
        stopping = true;
    }
    wake.notify_all();
    thread.join();
}

void DirectPaymentWorker::watch(const std::string& order_id, const std::string& seller_id) {
    {
        std::lock_guard<std::mutex> lock(mutex);
        if(!watched.emplace(order_id, seller_id).second) return;
        new_watch = true;
    }
    wake.notify_all();
}

DirectPaymentStates DirectPaymentWorker::states() const {
    std::lock_guard<std::mutex> lock(mutex);
    return current;
}

void DirectPaymentWorker::run() {
    std::unique_ptr<Session> session;
    while(!stopping) {
        std::map<std::string, std::string> watching;
        {
            std::lock_guard<std::mutex> lock(mutex);
            watching = watched;
            new_watch = false;
        }
        bool differs = false;
        try {
            if(!session) session = build();
            auto& payments = session->payments();
            for(const auto& [order_id, seller_id] : watching) payments.watch(order_id, seller_id);
            try {
                payments.poll([this] { return stopping.load(); });
            } catch(const std::exception&) {} // tried again, and what was saved is shown below
            DirectPaymentStates states = payments.states();
            std::lock_guard<std::mutex> lock(mutex);
            differs = states.size() != current.size();
            for(const auto& [order, state] : states) {
                const auto old = current.find(order);
                differs = differs || old == current.end() || old->second.address != state.address
                    || old->second.received != state.received || old->second.confirmed != state.confirmed;
            }
            current = std::move(states);
        } catch(const std::exception&) {} // the database cannot be opened now
        if(differs && !stopping) changed();
        std::unique_lock<std::mutex> lock(mutex);
        wake.wait_for(lock, interval, [this] { return stopping.load() || new_watch; });
    }
    session.reset(); // the database closes on this thread
}

}
