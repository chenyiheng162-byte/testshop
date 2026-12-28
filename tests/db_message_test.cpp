// Run with db_message_test.py. Only the daemon thread can see its SQLite failures.
#include "keep_records/proto_shim.hpp"
#include "database/database.hpp"
#include "market/cart.hpp"
#include "market/message.hpp"
#include "market/user.hpp"
#include "protocol/p2p/dht_rescode.hpp"
#include "protocol/p2p/key_mapper.hpp"
#include "protocol/transport/client.hpp"
#include "protocol/transport/put_result.hpp"
#include "version.hpp"
#include <deque>
#include <future>
#include <thread>

#define LOGGER_HPP_NEROSHOP
namespace neroshop {
template<class... T> void log_debug(T&&...) {}
template<class... T> void log_info(T&&...) {}
template<class... T> void log_warn(T&&...) {}
template<class... T> void log_error(T&&...) {}
template<class... T> void log_trace(T&&...) {}
}
#include "database/sqlite3/sqlite3.cpp"

namespace neroshop {
constexpr int NEROSHOP_DHT_REPLICATION_FACTOR = 3, NEROSHOP_DHT_MAX_CLOSEST_NODES = 20;
constexpr int NEROSHOP_RSA_DEFAULT_BITS = 4096;
db::Sqlite3* get_database() { static db::Sqlite3 db("data.sqlite3"); return &db; }

struct Peer { std::string address; int port; std::string id; int status, distance; };
struct Node {
    KeyMapper mapper;
    std::mutex announce_mutex;
    std::vector<std::string> announce_log, attempts;
    std::map<std::string, std::string> memory;
    int peers = 1;
    int send_put(const std::string& key, const std::string&) {
        assert(!memory.count(key));
        // A small peer delay keeps the first timeout clear of the SQLite deadline.
        if (attempts.empty()) std::this_thread::sleep_for(std::chrono::milliseconds(100));
        attempts.push_back(key);
        return peers;
    }
    bool store(const std::string& key, const std::string& value) {
        memory[key] = value;
        return true;
    }
    int cache(const std::string&, const std::string&);
    void map(const std::string& key, const std::string& value) { mapper.add(key, value); }
    static bool is_value_publishable(std::string) { return true; }
    std::string get_id() { return "node"; }
    // Other RPC methods are unused.
    bool has_key(std::string) { return false; }
    bool has_key_cached(std::string) { return false; }
    bool prune_if_stale(std::string, std::string) { return false; }
    bool remove(std::string) { return false; }
    bool remove_all() { return false; }
    bool validate(std::string, std::string) { return false; }
    std::string send_get(std::string) { return {}; }
    std::string get(std::string) { return {}; }
    std::string get_local(const std::string& key) { return has_key(key) ? get(key) : get_cached(key); }
    std::string get_cached(std::string) { return {}; }
    std::string get_address() { return {}; }
    std::string get_network_type_as_string() { return {}; }
    int get_port() { return 0; }
    int get_peer_count() { return 0; }
    int get_active_peer_count() { return 0; }
    int get_idle_peer_count() { return 0; }
    int get_data_count() { return 0; }
    int get_data_ram_usage() { return 0; }
    Node* get_tor_manager() { return nullptr; }
    int get_bootstrap_progress() { return 0; }
    std::deque<Peer> get_peers() { return {}; }
    std::deque<Peer> get_providers(std::string) { return {}; }
    std::vector<Node*> find_node(std::string, int) { return {}; }
} node;

namespace crypto {
std::string sha3_256(const std::string&) { return {}; }
std::string rsa_public_encrypt(const std::string& key, const std::string&) {
    return key.empty() ? "" : "encrypted";
}
}
std::string base64_encode(const std::string& s) { return s; }
enum class monero_message_signature_type { SIGN_WITH_SPEND_KEY };
struct Wallet {
    std::string sign_message(std::string, monero_message_signature_type) { return "signature"; }
} signer;
struct Serializer {
    static auto serialize(const Message& msg) {
        static char key = 'a';
        nlohmann::json data = {{"metadata", "message"}, {"recipient_id", msg.recipient_id},
                               {"content", msg.content}};
        return std::make_pair(std::string(64, key++), data.dump());
    }
};
User::User() : wallet(&signer), id("buyer") {}
User::~User() = default;
void User::on_order_received() {}
Cart::~Cart() = default;
struct QString {
    std::string text;
    std::string toStdString() const { return text; }
};
struct UserManager {
    User* _user;
    bool sendMessage(const QString&, const QString&, const QString&);
};

Client::Client() { connection_lost = false; }
Client::~Client() = default;
Client* Client::get_main_client() { static Client client; return &client; }
}
#include "message.inc"

namespace neroshop {
static std::future<std::vector<uint8_t>> pending;
static bool damage_reply = false;
#ifdef CHECKED_SEND
bool Client::send(const std::vector<uint8_t>& bytes) {
#else
void Client::send(const std::vector<uint8_t>& bytes) {
#endif
    assert(!pending.valid());
    pending = std::async(std::launch::async, [bytes] {
        return rpc::protobuf_process(bytes, node, true);
    });
#ifdef CHECKED_SEND
    return true;
#endif
}
ssize_t Client::receive(std::vector<uint8_t>& response, int timeout_ms) {
    if (pending.wait_for(std::chrono::milliseconds(timeout_ms)) != std::future_status::ready)
        return -1;
    response = pending.get();
    if (damage_reply) response = {0xff};
    return response.size();
}
}

int main() {
    using namespace neroshop;
    User user;
    UserManager manager{&user};
    auto send = [&] { return manager.sendMessage({"seller"}, {"draft"}, {"key"}); };
    auto db = get_database();
    assert(db->execute("CREATE TABLE hash_table(key TEXT UNIQUE, value TEXT);"
                       "CREATE TABLE mappings(search_term TEXT, key TEXT, content TEXT);") == SQLITE_OK);
    sqlite3* lock = nullptr;
    assert(sqlite3_open("data.sqlite3", &lock) == SQLITE_OK);
    assert(sqlite3_exec(lock, "BEGIN EXCLUSIVE", nullptr, nullptr, nullptr) == SQLITE_OK);
    static int notices = 0;
    db::WriteStatus::notify = [](int) { ++notices; };
    int failures = 0;
    auto check = [&](bool ok, const char* name) {
        std::cerr << (ok ? "PASS " : "FAIL ") << name << '\n';
        failures += !ok;
    };

    // The default SQLite busy timeout consumes the entire IPC reply budget.
    bool accepted = send();
    assert(pending.valid());
    pending.wait();
    check(!accepted && !notices, "late write error cannot count as success");
    check(db->get_error().first == SQLITE_BUSY && node.attempts.size() == 1 &&
          node.memory.size() == 1 && node.announce_log.empty(), "one peer attempt before failed cache");

    assert(db->execute("PRAGMA busy_timeout=20") == SQLITE_OK);
    check(!send() && notices == 1, "drain late reply and surface a prompt write error");
    assert(sqlite3_exec(lock, "ROLLBACK", nullptr, nullptr, nullptr) == SQLITE_OK);
    assert(sqlite3_close(lock) == SQLITE_OK);
    check(node.attempts.size() == 2 && node.attempts[0] != node.attempts[1] &&
          !db->get_integer("SELECT count(*) FROM hash_table") &&
          !db->get_integer("SELECT count(*) FROM mappings"), "retry uses another key, no locked rows");

    assert(db->execute("CREATE TRIGGER fail BEFORE INSERT ON mappings BEGIN "
                       "SELECT RAISE(ABORT, 'blocked'); END;") == SQLITE_OK);
    check(!send() && notices == 2 && node.announce_log.size() == 1 &&
          db->get_integer("SELECT count(*) FROM hash_table") == 1 &&
          !db->get_integer("SELECT count(*) FROM mappings"), "mapping failure after durable cache");
    assert(db->execute("DROP TRIGGER fail") == SQLITE_OK);
    for (int peers : {0, 1, NEROSHOP_DHT_REPLICATION_FACTOR}) {
        node.peers = peers;
        check(send(), "saved locally with zero, partial or full replication");
    }
    db::Sqlite3 reopened("data.sqlite3", SQLITE_OPEN_READONLY);
    check(reopened.get_integer("SELECT count(*) FROM hash_table") == 4 &&
          reopened.get_integer("SELECT count(*) FROM mappings WHERE search_term='seller'") == 3 &&
          !reopened.get_integer("SELECT count(*) FROM mappings WHERE search_term='buyer'"),
          "reopen finds recipient mappings only");
    check(!manager.sendMessage({"seller"}, {"draft"}, {""}) && node.attempts.size() == 6,
          "encryption failure does not consume draft or publish");
    damage_reply = true;
    check(!send() && node.attempts.size() == 7 && notices == 2 &&
          reopened.get_integer("SELECT count(*) FROM mappings") == 4,
          "damaged reply after commit does not trigger an automatic retry");
    damage_reply = false;
    check(send() && node.attempts.size() == 8 &&
          reopened.get_integer("SELECT count(DISTINCT key) FROM mappings") == 5,
          "manual resend of the same draft can create a second record");
    return failures != 0;
}
