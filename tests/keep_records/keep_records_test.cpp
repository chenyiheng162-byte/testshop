// End-to-end offline tests compiling real neroshop SQLite3, KeyMapper, protobuf_process,
// Node (send_get, validate, expire, cache, put, remove, map, providers), Cart, Seller, User,
// and ValueLoader code against a minimal in-process IPC/P2P transport.
#include "../../src/core/database/database.hpp"
#include "../../src/core/market/cart.hpp"
#include "../../src/core/market/rating.hpp"
#include "../../src/core/protocol/p2p/dht_rescode.hpp"
#include "../../src/core/protocol/p2p/key_mapper.hpp"
#include "../../src/core/protocol/p2p/node.hpp"
#include "../../src/core/protocol/p2p/routing_table.hpp"
#include "../../src/core/protocol/p2p/signed_text.hpp"
#include "../../src/core/protocol/transport/client.hpp"
#include "../../src/core/protocol/transport/put_result.hpp"
#include "../../src/core/tools/logger.hpp"
#include "../../src/core/tools/string.hpp"
#include "../../src/core/tools/timestamp.hpp"
#include "../../src/core/version.hpp"
#include "../../src/gui/value_loader.hpp"
#include "../../src/core/network/tor_manager.hpp"

#ifdef HAS_GET_VALUE_HPP
#include "../../src/core/protocol/transport/get_value.hpp"
#endif

#include <nlohmann/json.hpp>

#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <filesystem>
#include <functional>
#include <iomanip>
#include <iostream>
#include <map>
#include <memory>
#include <mutex>
#include <random>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

namespace neroshop {

// ---------------------------------------------------------------------------
// Real databases (in-memory SQLite3 with real FTS5 mappings + hash_table + cart)
// ---------------------------------------------------------------------------
static std::unique_ptr<db::Sqlite3> g_dht_db;
static std::unique_ptr<db::Sqlite3> g_client_db;
static Node* g_node = nullptr;

db::Sqlite3* get_database() { return g_dht_db.get(); }
db::Sqlite3* get_client_database() { return g_client_db.get(); }

static void reset_databases() {
    g_dht_db = std::make_unique<db::Sqlite3>(":memory:");
    g_dht_db->execute(
        "CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content, "
        "tokenize = \"porter unicode61 remove_diacritics 1 tokenchars '-_:'\");");
    g_dht_db->execute("CREATE TABLE hash_table(key TEXT, value TEXT, UNIQUE(key));");

    g_client_db = std::make_unique<db::Sqlite3>(":memory:");
    g_client_db->execute("CREATE TABLE cart(uuid TEXT, user_id TEXT);");
    g_client_db->execute("CREATE TABLE cart_item(cart_id TEXT, listing_key TEXT, quantity INTEGER, seller_id TEXT);");
}

// ---------------------------------------------------------------------------
// Real UTC timestamp helpers (without Boost dependency)
// ---------------------------------------------------------------------------
namespace timestamp {
std::string get_current_utc_timestamp() {
    std::time_t now = std::time(nullptr);
    std::tm utc{};
    gmtime_r(&now, &utc);
    std::ostringstream oss;
    oss << std::put_time(&utc, "%Y-%m-%dT%H:%M:%SZ");
    return oss.str();
}

#include "timestamp_real.inc"

std::string get_most_recent_timestamp(const std::string& t1, const std::string& t2) {
    std::tm tm1{}, tm2{};
    std::istringstream s1(t1), s2(t2);
    s1 >> std::get_time(&tm1, "%Y-%m-%dT%H:%M:%SZ");
    s2 >> std::get_time(&tm2, "%Y-%m-%dT%H:%M:%SZ");
    return (timegm(&tm1) > timegm(&tm2)) ? t1 : t2;
}
} // namespace timestamp

// ---------------------------------------------------------------------------
// Minimal Wallet & Serializer stubs for Seller::delist_item / set_stock_quantity
// and User::rate_seller / rate_item
// ---------------------------------------------------------------------------
class Wallet {
public:
    std::string address;
    std::string get_primary_address() const { return address; }
    bool verify_message(const std::string&, const std::string& sig) const {
        return sig.rfind("SigValid", 0) == 0;
    }
};

class Serializer {
public:
    static std::pair<std::string, std::string> serialize(const SellerRating& r) {
        nlohmann::json j = {
            {"metadata", "seller_rating"},
            {"rater_id", r.rater_id},
            {"seller_id", r.seller_id},
            {"comments", r.comments},
            {"score", r.score},
            {"signature", "SigValid" + std::string(85, 'a')},
        };
        return {std::string(64, '7'), j.dump()};
    }
    static std::pair<std::string, std::string> serialize(const ProductRating& r) {
        nlohmann::json j = {
            {"metadata", "product_rating"},
            {"rater_id", r.rater_id},
            {"product_id", r.product_id},
            {"comments", r.comments},
            {"stars", r.stars},
            {"signature", "SigValid" + std::string(85, 'a')},
        };
        return {std::string(64, '8'), j.dump()};
    }
    static std::pair<std::string, std::string> sign(const std::string& json_str, const Wallet&) {
        auto j = nlohmann::json::parse(json_str);
        j["signature"] = "SigValid" + std::string(85, 'b');
        return {std::string(64, '9'), j.dump()};
    }
};

// Minimal Seller/User class layouts exposing only the fields used by the real methods
// extracted from src/core/market/seller.cpp and src/core/market/user.cpp.
class User {
public:
    std::string id;
    Wallet* wallet = nullptr;
    RATING_RESULT rate_seller(const std::string& seller_id, int score, const std::string& comments);
    RATING_RESULT rate_item(const std::string& product_id, int stars, const std::string& comments);
    static int get_account_age(const std::string& user_id);
};

class Seller : public User {
public:
    void delist_item(const std::string& listing_key);
    void set_stock_quantity(const std::string& listing_key, int quantity);
    static void load_cart(Cart& cart, const std::string& user_id) { cart.load(user_id); }
};

// ---------------------------------------------------------------------------
// Simulated P2P network state controlled by tests
// ---------------------------------------------------------------------------
enum class PeerMode {
    ValidValue,
    Timeout,
    SendError,
    KeyNotFound,
    InvalidSignature,
    ExpiredValue,
};

struct NetSim {
    std::map<std::string, PeerMode> peer_modes;
    std::map<std::string, std::string> peer_values; // peer -> value to return
    std::deque<Peer> discovered_providers;          // returned by send_get_providers()
    int p2p_get_queries = 0;
    int ipc_get_calls = 0;
    int ipc_get_local_calls = 0;
    int ipc_remove_calls = 0;
    int ipc_put_calls = 0;
    bool verify_accept = true;
    bool discovery_timeout = false;
    bool no_reply = false;
    std::string last_network_key;
} g_net;

static void reset_net() { g_net = NetSim{}; }

// Stubs for unused Node subsystems referenced by node.hpp / protobuf.cpp / key_mapper.cpp
namespace crypto {
std::string sha3_256(const std::string&) { return std::string(64, '0'); }
}
class SamClient {};
class Socks5Client {};
int TorManager::get_bootstrap_progress() const { return 100; }

// Minimal Node constructors & P2P hooks driving real node_real.inc
static std::string generate_transaction_id() {
    static std::atomic<uint64_t> seq{1};
    return "tid-" + std::to_string(seq.fetch_add(1));
}

NetworkType Node::network_type_ = NetworkType::Tor;
#ifdef HAS_NODE_INSTANCE
Node* Node::instance = nullptr;
#endif

Node::Node(NetworkType network_type, std::shared_ptr<TorManager>)
    : check_counter(0), start_time(std::chrono::steady_clock::now()), running(true) {
    Node::network_type_ = network_type;
    this->id = "local-node-id";
    this->tor_address = "local.onion";
    this->port_ = NEROSHOP_P2P_DEFAULT_PORT;
    this->key_mapper = std::make_unique<KeyMapper>();
}

Node::Node(const std::string& address, uint16_t port)
    : check_counter(0), start_time(std::chrono::steady_clock::now()), running(true) {
    this->tor_address = address;
    this->port_ = port;
    this->id = "peer-" + address;
}

Node::~Node() = default;

std::string Node::get_id() const { return id; }
std::string Node::get_address() const { return tor_address; }
uint16_t Node::get_port() const { return port_.load(); }
std::string Node::get_network_type_as_string() { return "Tor"; }
std::shared_ptr<TorManager> Node::get_tor_manager() const { return nullptr; }
std::vector<Peer> Node::get_peers() const { return {}; }
int Node::get_peer_count() const { return 0; }
int Node::get_active_peer_count() const { return 0; }
int Node::get_idle_peer_count() const { return 0; }
int Node::get_data_count() const { return static_cast<int>(data.size()); }
int Node::get_data_ram_usage() const { return 0; }
std::vector<std::shared_ptr<Node>> Node::find_node(const std::string&, int) const {
    if (!g_net.discovery_timeout && g_net.discovered_providers.empty()) return {};
    return {std::make_shared<Node>("directory.onion", NEROSHOP_P2P_DEFAULT_PORT)};
}
NodeStatus Node::get_status() const { return NodeStatus::Active; }
int Node::send_put(const std::string&, const std::string&) { return 0; }

bool Node::verify(const std::string& value) const {
    if (value.find("SigThrow") != std::string::npos) throw std::runtime_error("Verifier unavailable");
    if (!g_net.verify_accept) return false;
    auto j = nlohmann::json::parse(value, nullptr, false);
    if (!j.is_object()) return false;
    std::string md = j.value("metadata", "");
    if (md == "order" || md == "message") return true;
    std::string sig = j.value("signature", "");
    return sig.rfind("SigValid", 0) == 0;
}

void Node::send_query(const std::string& destination, uint16_t, const std::vector<uint8_t>& payload) {
    DhtMessage req;
    if (!req.ParseFromArray(payload.data(), static_cast<int>(payload.size())) || !req.has_query()) return;
    const bool discovery = req.query().query() == "get_providers";
    if (!discovery) ++g_net.p2p_get_queries;

    auto it_mode = g_net.peer_modes.find(destination);
    PeerMode mode = (it_mode != g_net.peer_modes.end()) ? it_mode->second : PeerMode::Timeout;
    if (discovery) mode = g_net.discovery_timeout ? PeerMode::Timeout : PeerMode::ValidValue;
    if (mode == PeerMode::SendError) {
        throw std::runtime_error("SOCKS5 connect refused (seller offline)");
    }
    if (mode == PeerMode::Timeout) {
        return; // Leave promise unfulfilled so send_get hits wait_for timeout
    }

    DhtMessage reply;
    if (mode == PeerMode::KeyNotFound) {
        auto* err = reply.mutable_error();
        err->set_code(static_cast<int>(DhtResultCode::RetrieveFailed));
        err->set_message("Key not found");
    } else {
        auto* r = reply.mutable_response();
        r->set_version(NEROSHOP_DHT_VERSION);
        r->set_tid(req.query().tid());
        if (discovery) {
            for (const auto& peer : g_net.discovered_providers) {
                auto* n = r->mutable_response()->add_nodes();
                n->set_address(peer.address);
                n->set_port(peer.port);
            }
        } else {
            (*r->mutable_response()->mutable_data())["value"] = g_net.peer_values[destination];
        }
    }

    std::vector<uint8_t> bytes(reply.ByteSizeLong());
    reply.SerializeToArray(bytes.data(), static_cast<int>(bytes.size()));
    std::scoped_lock lock(pending_mutex);
    auto pit = pending_requests.find(req.query().tid());
    if (pit != pending_requests.end()) {
        pit->second.set_value(std::move(bytes));
        pending_requests.erase(pit);
    }
}

// Include REAL Node methods extracted from src/core/protocol/p2p/node.cpp
#include "node_real.inc"

// ---------------------------------------------------------------------------
// In-process Client wired directly to REAL neroshop::rpc::protobuf_process()
// ---------------------------------------------------------------------------
static void ipc_call(const std::string& method,
                     const std::vector<std::pair<std::string, std::string>>& args,
                     std::vector<uint8_t>& reply) {
    reply.clear();
    if (!g_node) return;
    DhtMessage req;
    auto* q = req.mutable_query();
    q->set_version(NEROSHOP_DHT_VERSION);
    q->set_query(method);
    q->set_tid("ipc-1");
    for (const auto& [k, v] : args) (*q->mutable_args())[k] = v;
    std::vector<uint8_t> bytes(req.ByteSizeLong());
    req.SerializeToArray(bytes.data(), static_cast<int>(bytes.size()));
    reply = neroshop::rpc::protobuf_process(bytes, *g_node, /*ipc_mode=*/true);
}

Client::Client() : sockfd(1), socket_type(SocketType::Socket_TCP) {}
Client::~Client() = default;
bool Client::connect(uint16_t, std::string) { return true; }
void Client::shutdown() {}
Client* Client::get_main_client() {
    static Client instance;
    return &instance;
}
void Client::get(const std::string& key, std::vector<uint8_t>& response) {
    ++g_net.ipc_get_calls;
    g_net.last_network_key = key;
    if (g_net.no_reply) return;
    ipc_call("get", {{"key", key}}, response);
}
void Client::get(const std::string& key, std::vector<uint8_t>& response, int) {
    ++g_net.ipc_get_calls;
    g_net.last_network_key = key;
    if (g_net.no_reply) return;
    ipc_call("get", {{"key", key}}, response);
}
void Client::get_local(const std::string& key, std::vector<uint8_t>& response) {
    ++g_net.ipc_get_local_calls;
    ipc_call("get", {{"key", key}, {"local", "1"}}, response);
}
void Client::put(const std::string& key, const std::string& value, std::vector<uint8_t>& response) {
    ++g_net.ipc_put_calls;
    ipc_call("put", {{"key", key}, {"value", value}}, response);
}
void Client::set(const std::string& key, const std::string& value, std::vector<uint8_t>& response) {
    ipc_call("set", {{"key", key}, {"value", value}}, response);
}
void Client::remove(const std::string& key, std::vector<uint8_t>& response) {
    ++g_net.ipc_remove_calls;
    ipc_call("remove", {{"key", key}}, response);
}

// Include REAL Seller and User methods extracted from seller.cpp and user.cpp
#include "seller_real.inc"
#include "user_real.inc"

} // namespace neroshop

// ---------------------------------------------------------------------------
// Test helpers
// ---------------------------------------------------------------------------
using namespace neroshop;

static int g_failures = 0;

static void check(bool ok, const char* name) {
    std::printf("%s  %s\n", ok ? "PASS" : "FAIL", name);
    if (!ok) ++g_failures;
}

static bool has_mapping(const std::string& key) {
    return g_dht_db->get_integer_params(
        "SELECT EXISTS(SELECT 1 FROM mappings WHERE key = ?1)", {key}) == 1;
}

static bool has_hash_table(const std::string& key) {
    return g_dht_db->get_integer_params(
        "SELECT EXISTS(SELECT 1 FROM hash_table WHERE key = ?1)", {key}) == 1;
}

static std::string make_key(char c) { return std::string(64, c); }

static std::string make_listing_json(const std::string& listing_id,
                                     const std::string& seller_id,
                                     const std::string& name,
                                     const std::string& sig_prefix = "SigValid",
                                     const std::string& expiration = "") {
    nlohmann::json j = {
        {"metadata", "listing"},
        {"id", listing_id},
        {"seller_id", seller_id},
        {"quantity", 5},
        {"price", 1.25},
        {"currency", "XMR"},
        {"condition", "new"},
        {"date", "2026-12-01T00:00:00Z"},
        {"signature", sig_prefix + std::string(93 - sig_prefix.size(), 'a')},
        {"product", {
            {"id", "prod-" + listing_id},
            {"name", name},
            {"description", "desc"},
            {"category", "Electronics"},
        }},
    };
    if (!expiration.empty()) j["expiration_date"] = expiration;
    return j.dump();
}

static std::string make_rating_json(const std::string& metadata,
                                    const std::string& target_field,
                                    const std::string& target_id,
                                    const std::string& rater_id) {
    nlohmann::json j = {
        {"metadata", metadata},
        {target_field, target_id},
        {"rater_id", rater_id},
        {"comments", "good"},
        {"signature", "SigValid" + std::string(85, 'a')},
    };
    if (metadata == "seller_rating") j["score"] = 1;
    else j["stars"] = 5;
    return j.dump();
}

static std::string make_user_json(const std::string& user_id, const std::string& display_name) {
    nlohmann::json j = {
        {"metadata", "user"},
        {"monero_address", user_id},
        {"display_name", display_name},
        {"public_key", "-----BEGIN PUBLIC KEY-----\nTEST\n-----END PUBLIC KEY-----"},
        {"created_at", "2026-01-01T00:00:00Z"},
        {"signature", "SigValid" + std::string(85, 'a')},
    };
    return j.dump();
}

static void send_remote_map(Node& node, const std::string& key, const std::string& value) {
    DhtMessage msg;
    auto* q = msg.mutable_query();
    q->set_version(NEROSHOP_DHT_VERSION);
    q->set_query("map");
    q->set_tid("m-1");
    (*q->mutable_args())["id"] = "remote-seller-id";
    (*q->mutable_args())["key"] = key;
    (*q->mutable_args())["value"] = value;
    std::vector<uint8_t> req(msg.ByteSizeLong());
    msg.SerializeToArray(req.data(), static_cast<int>(req.size()));
    neroshop::rpc::protobuf_process(req, node, /*ipc_mode=*/false);
}

static void setup_fresh(std::unique_ptr<Node>& node) {
    reset_databases();
    reset_net();
#ifdef HAS_GET_VALUE_HPP
    neroshop::reset_get_value_backoff();
#endif
    node = std::make_unique<Node>(NetworkType::Tor);
    g_node = node.get();
}

int main() {
    Logger::instance().set_log_to_file(false);
    const std::string seller_addr = "5SellerAddressExample111111111111111111111111111111111111111111111111111111111111111111111111111";
    const std::string buyer_addr  = "5BuyerAddressExample2222222222222222222222222222222222222222222222222222222222222222222222222222";
    const Peer seller_peer{"seller.onion", NEROSHOP_P2P_DEFAULT_PORT};

    // -----------------------------------------------------------------------
    // 1. Seller goes offline once and comes back: record MUST stay in mappings
    //    and remain readable immediately when the seller returns.
    // -----------------------------------------------------------------------
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        const std::string k1 = make_key('1');
        const std::string listing1 = make_listing_json("list-1", seller_addr, "Hardware Wallet");
        send_remote_map(*node, k1, listing1);
        node->add_provider(k1, seller_peer);
        g_net.discovered_providers = {seller_peer};
        g_net.peer_values["seller.onion"] = listing1;

        g_client_db->execute_params("INSERT INTO cart(uuid, user_id) VALUES (?1, ?2)", {"cart-1", buyer_addr});
        g_client_db->execute_params(
            "INSERT INTO cart_item(cart_id, listing_key, quantity, seller_id) VALUES (?1, ?2, ?3, ?4)",
            {"cart-1", k1, "1", seller_addr});

        check(has_mapping(k1), "1.0 setup: listing is indexed in mappings");

        // 1a. Seller goes offline (connect refused), then comes back.
        g_net.peer_modes["seller.onion"] = PeerMode::SendError;
        Cart cart;
        Seller::load_cart(cart, buyer_addr);
        check(has_mapping(k1), "1.1 seller offline (connect error): listing mapping is kept after Cart::load");

        g_net.peer_modes["seller.onion"] = PeerMode::ValidValue;
        Seller::load_cart(cart, buyer_addr);
        check(has_mapping(k1) && cart.get_listing_name(k1) == "Hardware Wallet",
              "1.2 seller returns after connect error: listing mapping kept and Cart::load reads it");

        // 1b. Fresh listing: seller times out once, then comes back.
        const std::string k2 = make_key('h');
        const std::string listing2 = make_listing_json("list-h", seller_addr, "Faraday Bag");
        send_remote_map(*node, k2, listing2);
        node->add_provider(k2, seller_peer);
        g_net.peer_values["seller.onion"] = listing2;
        g_client_db->execute_params(
            "DELETE FROM cart_item WHERE cart_id = ?1", {"cart-1"});
        g_client_db->execute_params(
            "INSERT INTO cart_item(cart_id, listing_key, quantity, seller_id) VALUES (?1, ?2, ?3, ?4)",
            {"cart-1", k2, "1", seller_addr});

        g_net.peer_modes["seller.onion"] = PeerMode::Timeout;
        Seller::load_cart(cart, buyer_addr);
        check(has_mapping(k2), "1.3 seller offline (timeout): listing mapping is kept after Cart::load");
        check(g_net.p2p_get_queries == 3, "1.3b discovery does not repeat a known provider's timeout");

        g_net.peer_modes["seller.onion"] = PeerMode::ValidValue;
        Seller::load_cart(cart, buyer_addr);
        check(has_mapping(k2) && cart.get_listing_name(k2) == "Faraday Bag",
              "1.4 seller returns after timeout: listing mapping kept and Cart::load reads it");
    }

    // -----------------------------------------------------------------------
    // 2. Read once when there are NO peers at all: all local mappings MUST stay
    //    across Cart, User::rate_seller, User::rate_item, User::get_account_age,
    //    Seller::set_stock_quantity, and Seller::delist_item (before ownership check).
    // -----------------------------------------------------------------------
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        const std::string k_listing = make_key('2');
        const std::string k_srating = make_key('3');
        const std::string k_prating = make_key('4');
        const std::string k_user    = make_key('5');
        const std::string k_stock   = make_key('8');
        const std::string k_delist  = make_key('g');

        send_remote_map(*node, k_listing, make_listing_json("list-2", seller_addr, "USB Key"));
        send_remote_map(*node, k_srating, make_rating_json("seller_rating", "seller_id", seller_addr, buyer_addr));
        send_remote_map(*node, k_prating, make_rating_json("product_rating", "product_id", "prod-list-2", buyer_addr));
        send_remote_map(*node, k_user, make_user_json(seller_addr, "alice"));
        send_remote_map(*node, k_stock, make_listing_json("list-8", seller_addr, "Stock Item"));
        send_remote_map(*node, k_delist, make_listing_json("list-9", seller_addr, "Delist Item"));

        g_client_db->execute_params("INSERT INTO cart(uuid, user_id) VALUES (?1, ?2)", {"cart-2", buyer_addr});
        g_client_db->execute_params(
            "INSERT INTO cart_item(cart_id, listing_key, quantity, seller_id) VALUES (?1, ?2, ?3, ?4)",
            {"cart-2", k_listing, "1", seller_addr});

        // No providers, no peers at all.
        Cart cart;
        Seller::load_cart(cart, buyer_addr);
        check(has_mapping(k_listing), "2.1 no peers: Cart::load keeps listing in mappings");

        Wallet buyer_wallet{buyer_addr};
        User buyer;
        buyer.id = buyer_addr;
        buyer.wallet = &buyer_wallet;

        buyer.rate_seller(seller_addr, 1, "fast shipping");
        check(has_mapping(k_srating), "2.2 no peers: User::rate_seller keeps existing seller_rating in mappings");

        buyer.rate_item("prod-list-2", 5, "great");
        check(has_mapping(k_prating), "2.3 no peers: User::rate_item keeps existing product_rating in mappings");

        check(g_net.ipc_put_calls == 0, "2.3b missing replies cannot turn edits into new ratings");

        int age = User::get_account_age(seller_addr);
        (void)age;
        check(has_mapping(k_user), "2.4 no peers: User::get_account_age keeps user record in mappings");

        Wallet seller_wallet{seller_addr};
        Seller seller;
        seller.id = seller_addr;
        seller.wallet = &seller_wallet;

        seller.set_stock_quantity(k_stock, 10);
        check(has_mapping(k_stock), "2.5 no peers: Seller::set_stock_quantity keeps listing in mappings");

        seller.delist_item(k_delist);
        check(has_mapping(k_delist), "2.6 no peers: Seller::delist_item does not delete when get fails before ownership check");
#ifdef HAS_GET_VALUE_HPP
        const std::string message = R"({"metadata":"message","recipient_id":"bob","content":"ciphertext"})";
        const auto msg_key = crypto::sha3_256(message);
        send_remote_map(*node, msg_key, message);
        check(has_mapping(msg_key), "2.7 setup: message mapped under its content hash");
        std::string value;
        check(!get_dht_value(*Client::get_main_client(), msg_key, value, true) && has_mapping(msg_key),
              "2.7 unavailable message remains indexed");
#endif
        node->cache(k_listing, R"({"metadata":"listing","quantity":0})");
        Seller::load_cart(cart, buyer_addr);
        check(cart.get_items().size() == 1 && g_client_db->get_integer("SELECT COUNT(*) FROM cart_item") == 1,
              "2.8 incomplete zero-stock record cannot clear a saved cart row");
        auto sold = nlohmann::json::parse(make_listing_json("list-2", seller_addr, "USB Key"));
        sold["quantity"] = 0;
        node->cache(k_listing, sold.dump());
        Seller::load_cart(cart, buyer_addr);
        check(cart.get_items().empty() && g_client_db->get_integer("SELECT COUNT(*) FROM cart_item") == 0,
              "2.9 confirmed sellout still removes the cart row");
    }

    // -----------------------------------------------------------------------
    // 3. Counterexample A: Truly expired records MUST still be removed.
    // -----------------------------------------------------------------------
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        // 3a. Remote provider returns a validly signed listing whose expiration_date is in the past.
        const std::string k_remote_exp = make_key('a');
        const std::string future_listing = make_listing_json("list-exp1", seller_addr, "Fresh", "SigValid", "2099-01-01T00:00:00Z");
        const std::string expired_listing = make_listing_json("list-exp1", seller_addr, "Fresh", "SigValid", "2020-01-01T00:00:00Z");
        send_remote_map(*node, k_remote_exp, future_listing);
        node->add_provider(k_remote_exp, seller_peer);
        g_net.peer_modes["seller.onion"] = PeerMode::ValidValue;
        g_net.peer_values["seller.onion"] = expired_listing;

        check(has_mapping(k_remote_exp), "3.1a setup: remote listing in mappings");
        std::string got = node->send_get(k_remote_exp);
        check(got.empty() && !has_mapping(k_remote_exp),
              "3.1b remote expired record: send_get returns empty and removes key from mappings");

        // 3b. Locally cached record in hash_table has expired since it was stored.
        const std::string k_local_exp = make_key('b');
        node->cache(k_local_exp, expired_listing);
        node->map(k_local_exp, expired_listing);
        check(has_hash_table(k_local_exp) && has_mapping(k_local_exp),
              "3.2a setup: expired record persisted in local hash_table and mappings");
        std::string got_local = node->send_get(k_local_exp);
        check(got_local.empty() && !has_hash_table(k_local_exp) && !has_mapping(k_local_exp),
              "3.2b local expired record: send_get cleans up hash_table and mappings");
    }

    // -----------------------------------------------------------------------
    // Expiry is a property of the returned value, not of every copy of its key.
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);
        const auto key = make_key('a');
        const auto fresh = make_listing_json("id", seller_addr, "Fresh");
        const auto old = make_listing_json("id", seller_addr, "Old", "SigValid", "2020-02-29T12:00:00Z");
        send_remote_map(*node, key, fresh);
        node->add_provider(key, seller_peer);
        g_net.peer_modes[seller_peer.address] = PeerMode::ExpiredValue;
        g_net.peer_values[seller_peer.address] = old;
        g_net.discovered_providers = {{"second.onion", seller_peer.port}};
        check(node->send_get(key).empty() && has_mapping(key), "3.3 expired then timeout keeps index");
        node->map(key, fresh);
        g_net.peer_modes["second.onion"] = PeerMode::ValidValue;
        g_net.peer_values["second.onion"] = fresh;
        check(node->send_get(key) == fresh && has_mapping(key), "3.4 expired then valid keeps index");
        node->map(key, fresh);
        node->put(key, fresh);
        node->cache(key, fresh);
        send_remote_map(*node, key, old);
        check(node->get(key) == fresh && node->get_cached(key) == fresh && has_mapping(key),
              "3.5 expired announcement cannot erase a current local copy");
#ifdef HAS_GET_VALUE_HPP
        node->remove(key);
        node->cache(key, fresh);
        node->map(key, fresh);
        node->prune_if_stale(key, old);
        check(node->get_cached(key) == fresh && has_mapping(key), "3.6 stale read cannot erase replacement");
#endif
    }
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);
        const auto key = make_key('b');
        const auto listing = make_listing_json("id", seller_addr, "Legacy", "SigOld");
        auto record = nlohmann::json::parse(listing);
        auto retained = [&](const nlohmann::json& value) {
            node->cache(key, value.dump());
            node->map(key, listing);
            node->send_get(key);
            return node->get_cached(key) == value.dump() && has_mapping(key);
        };
        check(retained(record) && node->send_get(key) == listing, "3.7 old signature and no expiry remain readable");
        record["expiration_date"] = nullptr;
        check(retained(record), "3.8 null is not proof of expiry");
        record["expiration_date"] = "never";
        check(retained(record), "3.9 unparseable date is not proof of expiry");
        record["expiration_date"] = "2020-01-01T00:00:00Z";
        record.erase("metadata");
        check(retained(record), "3.10 missing metadata does not authorize deletion");
        record["metadata"] = "future_type";
        check(retained(record), "3.11 unknown record format is preserved");
        check(!timestamp::is_expired("2020-02-30T12:00:00Z") &&
              !timestamp::is_expired("2020-01-01T00:00:00Zjunk") &&
              !timestamp::is_expired("2020-01-01") &&
              !timestamp::is_expired("2020-01-01T00:00:00") &&
              timestamp::is_expired("2020-02-29T00:00:00Z") &&
              !timestamp::is_expired("2099-01-01T00:00:00Z"), "3.12 require a complete UTC calendar date");
        const auto now = std::time(nullptr);
        auto utc = [](std::time_t t) {
            std::tm tm{};
            gmtime_r(&t, &tm);
            std::ostringstream out;
            out << std::put_time(&tm, "%Y-%m-%dT%H:%M:%SZ");
            return out.str();
        };
        check(timestamp::is_expired(utc(now - 60)) && !timestamp::is_expired(utc(now + 60)),
              "3.12b UTC expiry near the current time ignores the local timezone");
        const std::string message = R"({"metadata":"message","recipient_id":"bob","expiration_date":"2020-01-01T00:00:00Z"})";
        node->cache(key, message);
        node->map(key, message);
        std::vector<uint8_t> reply;
        Client::get_main_client()->get_local(key, reply);
        check(!has_hash_table(key) && !has_mapping(key), "3.13 local-only read prunes expired message");
    }

    // 4. Counterexample B: Records failing validation MUST be rejected / cleaned up,
    //    WITHOUT letting one bad peer erase a key while an honest peer is offline.
    // -----------------------------------------------------------------------
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        // 4a. Incoming map with invalid signature must be rejected.
        const std::string k_bad_map = make_key('c');
        const std::string bad_listing = make_listing_json("list-bad", seller_addr, "BadSig", "SigBAD__");
        send_remote_map(*node, k_bad_map, bad_listing);
        check(!has_mapping(k_bad_map), "4.1 incoming map with invalid signature is not indexed");

        // 4b. Sole provider returns invalid value (no transient errors): cleaned up from mappings.
        const std::string k_sole_bad = make_key('d');
        const std::string good_listing = make_listing_json("list-d", seller_addr, "ItemD");
        send_remote_map(*node, k_sole_bad, good_listing);
        node->add_provider(k_sole_bad, seller_peer);
        g_net.peer_modes["seller.onion"] = PeerMode::ValidValue;
        g_net.peer_values["seller.onion"] = make_listing_json("list-d", seller_addr, "ItemD", "SigThrow");
        check(node->send_get(k_sole_bad).empty() && has_mapping(k_sole_bad),
              "4.1a verifier unavailable: keep the mapping for another attempt");
        g_net.peer_values["seller.onion"] = bad_listing;

        std::string got = node->send_get(k_sole_bad);
        check(got.empty() && !has_mapping(k_sole_bad),
              "4.2 sole provider returns invalid value: send_get cleans up mappings");

        // 4c. Malicious provider returns invalid value, honest seller is offline (times out):
        //     mapping MUST be preserved!
        const std::string k_mixed = make_key('e');
        const Peer bad_peer{"evil.onion", NEROSHOP_P2P_DEFAULT_PORT};
        send_remote_map(*node, k_mixed, good_listing);
        node->add_provider(k_mixed, bad_peer);
        node->add_provider(k_mixed, seller_peer);
        g_net.peer_modes["evil.onion"] = PeerMode::ValidValue;
        g_net.peer_values["evil.onion"] = bad_listing;
        g_net.peer_modes["seller.onion"] = PeerMode::Timeout;

        got = node->send_get(k_mixed);
        check(got.empty() && has_mapping(k_mixed),
              "4.3 bad peer + offline honest seller: mapping is NOT deleted");

        g_net.peer_modes["seller.onion"] = PeerMode::ValidValue;
        g_net.peer_values["seller.onion"] = good_listing;
        check(node->send_get(k_mixed) == good_listing && has_mapping(k_mixed),
              "4.3a a timeout must not leave the invalid peer as the only provider");

        node->map(k_sole_bad, good_listing);
        g_net.peer_values["seller.onion"] = bad_listing;
        g_net.peer_modes["seller.onion"] = PeerMode::InvalidSignature;
        g_net.discovery_timeout = true;
        check(node->send_get(k_sole_bad).empty() && has_mapping(k_sole_bad),
              "4.3b invalid reply with incomplete discovery keeps index");
        g_net.discovery_timeout = false;

        // 4d. Corrupted JSON in local hash_table is cleaned up on read.
        const std::string k_corrupt = make_key('f');
        node->map(k_corrupt, good_listing);
        node->cache(k_corrupt, "{not valid json");
        got = node->send_get(k_corrupt);
        check(got.empty() && !has_hash_table(k_corrupt) && !has_mapping(k_corrupt),
              "4.4 corrupted local hash_table record is cleaned up on read");
    }

    // -----------------------------------------------------------------------
    // 5. Counterexample C: Seller explicitly delists own listing -> MUST be removed,
    //    while non-owner cannot delist.
    // -----------------------------------------------------------------------
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        const std::string k_own = make_key('6');
        const std::string own_listing = make_listing_json("list-own", seller_addr, "Own Item");
        std::vector<uint8_t> put_resp;
        Client::get_main_client()->put(k_own, own_listing, put_resp);
        check(node->has_key(k_own) && has_hash_table(k_own) && has_mapping(k_own),
              "5.0 setup: seller published own listing locally");

        Wallet other_wallet{buyer_addr};
        Seller other;
        other.id = buyer_addr;
        other.wallet = &other_wallet;
        other.delist_item(k_own);
        check(node->has_key(k_own) && has_hash_table(k_own) && has_mapping(k_own),
              "5.1 non-owner delist_item refuses to delete");

        Wallet owner_wallet{seller_addr};
        Seller owner;
        owner.id = seller_addr;
        owner.wallet = &owner_wallet;
        owner.delist_item(k_own);
        check(!node->has_key(k_own) && !has_hash_table(k_own) && !has_mapping(k_own),
              "5.2 owner delist_item removes listing from data, hash_table, and mappings");
    }

    // -----------------------------------------------------------------------
    // An unreadable owner field must not throw or authorize a delist.
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);
        Wallet wallet{seller_addr};
        Seller owner;
        owner.wallet = &wallet;
        const auto key = make_key('6');
        node->map(key, make_listing_json("legacy", seller_addr, "Legacy"));
        node->cache(key, R"({"metadata":"listing"})");
        try {
            owner.delist_item(key);
            owner.set_stock_quantity(key, 3);
            check(has_hash_table(key) && has_mapping(key) && !g_net.ipc_remove_calls,
                  "5.3 incomplete listing survives seller actions");
        } catch (const nlohmann::json::exception&) {
            check(false, "5.3 incomplete listing survives seller actions");
        }
        auto user = nlohmann::json::parse(make_user_json(buyer_addr, "Alice"));
        user["public_key"] = nullptr;
        check(!node->validate(key, user.dump()), "5.4 invalid field type fails incoming validation");
        user["public_key"] = "key";
        user["avatar"] = {{"name","pic"}, {"size",1}, {"pieces",nullptr}, {"piece_size",1}};
        check(!node->validate(key, user.dump()), "5.5 invalid avatar fails incoming validation");
    }

    // 6. Dead key backoff: repeated misses back off instead of hitting network
    //    every time, while local hits and post-cooldown recovery still work.
    // -----------------------------------------------------------------------
#ifdef HAS_GET_VALUE_HPP
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        const std::string k_dead = make_key('7');
        const std::string listing = make_listing_json("list-dead", seller_addr, "Dead Item");
        send_remote_map(*node, k_dead, listing);
        node->add_provider(k_dead, seller_peer);
        g_net.discovered_providers = {seller_peer};
        g_net.peer_modes["seller.onion"] = PeerMode::SendError;
        g_net.peer_values["seller.onion"] = listing;

        auto now = std::chrono::steady_clock::now();
        std::string val;

        // Miss #1: hits network, grants 1 free immediate retry.
        int before = g_net.ipc_get_calls;
        check(!neroshop::get_dht_value(*Client::get_main_client(), k_dead, val, true, now),
              "6.1 miss #1 returns false");
        check(g_net.ipc_get_calls == before + 1, "6.1b miss #1 queried network");

        // Miss #2 immediately: allowed (free retry), enters 30s cooldown.
        before = g_net.ipc_get_calls;
        check(!neroshop::get_dht_value(*Client::get_main_client(), k_dead, val, true, now),
              "6.2 miss #2 (immediate free retry) returns false");
        check(g_net.ipc_get_calls == before + 1, "6.2b miss #2 queried network");

        // During cooldown (+10s): skips network get, uses fast get_local only.
        before = g_net.ipc_get_calls;
        int local_before = g_net.ipc_get_local_calls;
        check(!neroshop::get_dht_value(*Client::get_main_client(), k_dead, val, true, now + std::chrono::seconds(10)),
              "6.3 during cooldown returns false without network wait");
        check(g_net.ipc_get_calls == before && g_net.ipc_get_local_calls == local_before + 1,
              "6.3b during cooldown skipped network get and checked local only");

        // After cooldown (+31s) with seller back online: retries network and succeeds!
        g_net.peer_modes["seller.onion"] = PeerMode::ValidValue;
        before = g_net.ipc_get_calls;
        check(neroshop::get_dht_value(*Client::get_main_client(), k_dead, val, true, now + std::chrono::seconds(31)) &&
                  val == listing,
              "6.4 after cooldown seller is back: network retry succeeds and clears backoff");
        check(g_net.ipc_get_calls == before + 1 && has_mapping(k_dead),
              "6.4b after cooldown queried network and kept mapping");
    }

    // -----------------------------------------------------------------------
    // Simulate an IPC timeout on every network get. Local replies still work.
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);
        g_client_db->execute_params("INSERT INTO cart(uuid, user_id) VALUES (?1, ?2)", {"slow", buyer_addr});
        const auto key = make_key('9');
        for (char c = '0'; c <= '9'; ++c) {
            g_client_db->execute_params("INSERT INTO cart_item VALUES (?1, ?2, ?3, ?4)",
                                        {"slow", make_key(c), "1", seller_addr});
        }
        node->cache(key, make_listing_json("last", seller_addr, "Last local item"));
        g_net.no_reply = true;
        Cart cart;
        Seller::load_cart(cart, buyer_addr);
        check(g_net.ipc_get_calls == 1 && g_net.ipc_get_local_calls == 9 &&
              cart.get_listing_name(key) == "Last local item", "6.5 one timeout still allows later local hits");
        // Simulate returning after the clock cooldown elapsed.
        neroshop::detail::missed_keys_map()[make_key('0')].retry_at = {};
        Seller::load_cart(cart, buyer_addr);
        check(g_net.last_network_key == make_key('1'), "6.5b next scan advances beyond a slow first key");
        check(g_net.ipc_get_calls == 2 && cart.get_listing_name(key) == "Last local item",
              "6.6 reopening does not repeat every timeout");
        std::string value;
        const auto now = std::chrono::steady_clock::now();
        reset_get_value_backoff();
        for (int i = 0; i <= 5000; ++i) {
            for (int j = 0; j < 2; ++j) get_dht_value(*Client::get_main_client(), std::to_string(i), value, true, now);
        }
        const auto before = g_net.ipc_get_calls;
        for (int i = 0; i <= 5000; ++i) get_dht_value(*Client::get_main_client(), std::to_string(i), value, true, now);
        check(g_net.ipc_get_calls - before <= 2, "6.7 cache capacity does not reset every cooldown");
    }

    // 7. ValueLoader negative backoff: second immediate reload of a missing key
    //    does not hit network again during cooldown, and keeps mapping intact.
    // -----------------------------------------------------------------------
    {
        std::unique_ptr<Node> node;
        setup_fresh(node);

        const std::string k_vl = make_key('0');
        const std::string listing = make_listing_json("list-vl", seller_addr, "Catalog Item");
        send_remote_map(*node, k_vl, listing);

        std::mutex cb_mtx;
        std::condition_variable cb_cv;
        int cb_count = 0;
        ValueLoader::Result last_res = ValueLoader::Result::NoReply;

        ValueLoader loader([&](const std::string&, const std::string&, ValueLoader::Result r) {
            {
                std::scoped_lock lk(cb_mtx);
                last_res = r;
                ++cb_count;
            }
            cb_cv.notify_all();
        }, NEROSHOP_IPC_DEFAULT_PORT);

        int before = g_net.ipc_get_calls;
        loader.load(k_vl);
        {
            std::unique_lock lk(cb_mtx);
            cb_cv.wait_for(lk, std::chrono::seconds(2), [&] { return cb_count >= 1; });
        }
        loader.acknowledge();
        loader.cancel(k_vl);
        check(cb_count == 1 && last_res == ValueLoader::Result::NotFound && g_net.ipc_get_calls == before + 1,
              "7.1 ValueLoader first miss queries network once and reports NotFound");

        // Second immediate load within the 2s miss cooldown must skip network get.
        before = g_net.ipc_get_calls;
        loader.load(k_vl);
        {
            std::unique_lock lk(cb_mtx);
            cb_cv.wait_for(lk, std::chrono::seconds(2), [&] { return cb_count >= 2; });
        }
        loader.acknowledge();
        loader.cancel(k_vl);
        check(cb_count == 2 && last_res == ValueLoader::Result::NotFound && g_net.ipc_get_calls == before,
              "7.2 ValueLoader immediate reload during miss cooldown skips network get");
        check(has_mapping(k_vl), "7.3 ValueLoader miss keeps mapping intact");

        auto fresh = [&](const std::string& key) {
            auto done = std::make_shared<std::promise<ValueLoader::Result>>();
            auto result = done->get_future();
            loader.loadFresh(key, [done](auto, const auto&, const auto&, auto r) { done->set_value(r); });
            if (result.wait_for(std::chrono::seconds(2)) != std::future_status::ready)
                throw std::runtime_error("Seller page callback timed out");
            return result.get();
        };
        const auto profile = make_key('1');
        before = g_net.ipc_get_calls;
        check(fresh(profile) == ValueLoader::Result::NotFound && fresh(profile) == ValueLoader::Result::NotFound &&
              g_net.ipc_get_calls == before + 1, "7.4 repeated seller page skips a recent miss");
        node->cache(profile, listing);
        check(fresh(profile) == ValueLoader::Result::Found, "7.5 local recovery during seller cooldown");

        g_net.no_reply = true;
        const auto slow = make_key('2');
        before = g_net.ipc_get_calls;
        for (int i = 0; i < 2; ++i) {
            loader.load(slow);
            std::unique_lock lk(cb_mtx);
            cb_cv.wait_for(lk, std::chrono::seconds(2), [&] { return cb_count >= 3 + i; });
            loader.acknowledge();
            loader.cancel(slow);
        }
        check(cb_count == 4 && last_res == ValueLoader::Result::NoReply && g_net.ipc_get_calls == before + 1,
              "7.6 catalog IPC timeout backs off without reporting deletion");
    }
#endif

    std::printf("\nTotal failures: %d\n", g_failures);
    return g_failures ? 1 : 0;
}
