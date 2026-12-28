// Run with tests/rpc_errors.py. Only the node and envelope are stand-ins.
#include "src/core/protocol/p2p/dht_rescode.hpp"
#include "src/core/version.hpp"
#include <deque>
#include <map>
#include <vector>
#include <variant>
#include <cstdint>

constexpr int NEROSHOP_DHT_REPLICATION_FACTOR = 3, NEROSHOP_DHT_MAX_CLOSEST_NODES = 20;
#if __has_include("src/core/database/write_status.hpp")
#include "src/core/database/write_status.hpp"
#else
constexpr int SQLITE_OK = 0;
#endif
namespace neroshop {
using Fields = std::map<std::string, std::string>;
struct Peer { std::string address; int port; std::string id; int status, distance; };
struct Node {
    int sent = 0;
    bool saved = false;
    bool has_key(const std::string&) { return true; }
    bool has_key_cached(const std::string&) { return false; }
    bool prune_if_stale(const std::string&, const std::string&) { return false; }
    bool remove(const std::string&) { return false; }
    bool remove_all() { return false; }
    bool store(std::string, std::string) { return saved; }
    bool cache(std::string, std::string) { return saved; }
    static bool is_value_publishable(std::string) { return true; }
    bool validate(std::string, std::string) { return true; }
    void map(std::string, std::string) {}
    int send_put(std::string, std::string) { return sent; }
    std::string send_get(std::string) { return {}; }
    std::string get(std::string) { return {}; }
    std::string get_local(const std::string& key) { return has_key(key) ? get(key) : get_cached(key); }
    std::string get_cached(std::string) { return {}; }
    std::string get_id() { return "node"; }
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
};
namespace db {
struct Sqlite3 {
    int get_integer_params(std::string, std::vector<std::string>) { return 0; }
    int execute_params(std::string, std::vector<std::string>) { return 0; }
};
}
db::Sqlite3* get_database() { static db::Sqlite3 db; return &db; }

#ifdef REAL_PROTOBUF
}
#include "message.pb.h"
namespace neroshop {
#else
// Model the generated oneof accessors. No wire encoding is tested in this mode.
struct NodeInfo {
    void set_address(std::string) {}
    void set_id(std::string) {}
    void set_distance(int) {}
    void set_status(int) {}
    void set_port(int) {}
};
struct Query {
    std::string v, method;
    Fields fields;
    auto version() const { return v; }
    auto query() const { return method; }
    auto tid() const { return "42"; }
    const auto& args() const { return fields; }
};
struct Response {
    Fields fields;
    std::string id;
    void set_tid(std::string t) { id = t; }
    void set_version(std::string) {}
    Response* mutable_response() { return this; }
    Fields* mutable_data() { return &fields; }
    NodeInfo* add_nodes() { return nullptr; }
};
struct Error {
    int number = 0;
    std::string text;
    void set_code(int c) { number = c; }
    void set_message(std::string m) { text = m; }
    void set_data(std::string) {}
    auto message() const { return text; }
};
struct DhtMessage {
    std::variant<std::monostate, Query, Response, Error> msg;
    bool has_query() const { return msg.index() == 1; }
    bool has_response() const { return msg.index() == 2; }
    bool has_error() const { return msg.index() == 3; }
    const auto& query() const { return std::get<Query>(msg); }
    Response* mutable_response() { return has_response() ? &std::get<Response>(msg) : &msg.emplace<Response>(); }
    Error* mutable_error() { return has_error() ? &std::get<Error>(msg) : &msg.emplace<Error>(); }
    int ByteSizeLong() const { return 1; }
    bool ParseFromArray(const void*, int);
    void SerializeToArray(void*, int) const;
};
DhtMessage input, output;
bool DhtMessage::ParseFromArray(const void*, int n) { *this = input; return n != 1; }
void DhtMessage::SerializeToArray(void*, int) const { output = *this; }
#endif
}

#include "handler.inc"

int main() {
    using namespace neroshop;
    using Code = DhtResultCode;
    int failures = 0;
    Node node;
    auto check = [&](std::string method, bool ipc, Code code, std::string expected) {
        Fields fields{{"key","k"},{"value","v"}};
        if (method != "no-id") fields["id"] = "caller";
        std::string version = method == "version" ? "old" : NEROSHOP_DHT_VERSION;
        std::string bytes;
#ifdef REAL_PROTOBUF
        DhtMessage input, output;
        if (method != "no-query") {
            auto* q = input.mutable_query();
            q->set_version(version);
            q->set_query(method);
            q->set_tid("42");
            for (auto& [k,v] : fields) (*q->mutable_args())[k] = v;
        }
        bytes = input.SerializeAsString();
#else
        input = {};
        if (method != "no-query") input.msg = Query{version, method, fields};
#endif
        if (method == "parse") bytes = "\xff";
        auto reply = rpc::protobuf_process({bytes.begin(), bytes.end()}, node, ipc);
#ifdef REAL_PROTOBUF
        if (!output.ParseFromArray(reply.data(), reply.size())) throw std::runtime_error("bad reply");
        int actual = output.error().code();
        auto text = output.error().message();
        auto tid = output.response().tid();
#else
        auto error = output.has_error() ? std::get<Error>(output.msg) : Error{};
        int actual = error.number;
        auto text = error.text;
        auto tid = output.has_response() ? std::get<Response>(output.msg).id : "";
#endif
        bool pass = code == Code::Success ? output.has_response() && tid == "42"
            : output.has_error() && !output.has_response() && actual == int(code) && text == expected;
        std::cout << (pass ? "PASS " : "FAIL ") << (ipc ? "ipc " : "peer ") << method
                  << (output.has_error() ? " Error " : " Response ") << actual << " " << text << "\n";
        failures += !pass;
    };
    check("parse", true, Code::ParseError, "Parse error");
    check("no-query", true, Code::ParseError, "No query message");
    check("version", true, Code::ParseError, "Version mismatch");
    check("no-id", false, Code::ParseError, "Missing id in args");
    check("get", false, Code::RetrieveFailed, "Key not found");
    check("get", true, Code::RetrieveFailed, "Key not found");
    check("put", false, Code::StoreFailed, "Store failed");
    check("put", true, Code::StoreFailed, "Store failed");
    check("remove", true, Code::RemoveFailed, "Remove failed");
    check("clear", true, Code::RemoveFailed, "Remove failed");
    check("unknown", true, Code::ParseError, "Unknown method");
    node.saved = true;
    check("put", true, Code::StoreToSelf, "Store to self");
    node.sent = 1;
    check("set", true, Code::StorePartial, "Store partial");
    node.sent = 3;
    check("put", true, Code::Success, "");
    check("ping", false, Code::Success, "");
    return failures != 0;
}
