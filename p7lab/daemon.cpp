// LAB ONLY: the Tor path of src/daemon/main.cpp (TorManager, Node, dht_server) without RPC and wallet.
// A listing is stored through protobuf_process(ipc_mode), the same call the GUI makes over IPC.
#include "core/protocol/p2p/node.hpp"
#include "core/protocol/p2p/routing_table.hpp"
#include "core/network/tor_manager.hpp"
#include "core/network/sam_client.hpp"
#include "core/network/socks5_client.hpp"
#include "core/protocol/p2p/key_mapper.hpp"
#include "core/protocol/rpc/protobuf.hpp"
#include "core/database/database.hpp"
#include "core/crypto/sha3.hpp"
#include "core/version.hpp"
#include <thread>
#include <fstream>
#include <cstdlib>
#ifndef JOIN
#define JOIN node.join()
#endif
using namespace neroshop;
namespace neroshop::timestamp { bool is_expired(const std::string&) { return false; }
std::string get_most_recent_timestamp(const std::string& a, const std::string& b) { return a > b ? a : b; } }
static void put_listing(Node& node, const std::string& id) {
    nlohmann::json j; j["metadata"] = "listing"; j["id"] = id; j["seller_id"] = "seller"; j["signature"] = "Sig" + std::string(90, 'x');
    j["product"]["id"] = id; j["product"]["name"] = "test item " + id;
    if (const char* big = getenv("LAB_BIG")) { static int c = 0; if (c++ == 0) j["product"]["description"] = std::string(atoi(big), 'd'); }
    neroshop::DhtMessage m; auto* q = m.mutable_query(); q->set_query("put"); q->set_version(NEROSHOP_DHT_VERSION);
    (*q->mutable_args())["key"] = crypto::sha3_256(id); (*q->mutable_args())["value"] = j.dump();
    std::vector<uint8_t> b(m.ByteSizeLong()); m.SerializeToArray(b.data(), b.size());
    auto t = std::chrono::steady_clock::now();
    auto r = rpc::protobuf_process(b, node, true); neroshop::DhtMessage a; a.ParseFromArray(r.data(), r.size());
    std::cout << "LAB put " << id << (a.has_error() ? " ERROR " + a.error().message() : " ok") << " in " << std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t).count() << "ms" << std::endl;
}
int main(int, char** argv) {
    signal(SIGPIPE, SIG_IGN); // LAB: PR #370 does this, without it nodes die at random and hide what we measure
    setvbuf(stdout, nullptr, _IOLBF, 0);
    std::filesystem::create_directories(get_default_database_path());
    auto* db = neroshop::get_database();
    if (!db->table_exists("mappings")) db->execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content);");
    auto tm = std::make_shared<TorManager>(static_cast<uint16_t>(atoi(argv[1])));
    tm->start_tor();
    Node node(NetworkType::Tor, tm);
    std::cout << "LAB up " << node.get_address() << ":" << node.get_port() << " seed=" << node.is_hardcoded() << std::endl;
    if (const char* l = getenv("LAB_LISTING")) { int n = getenv("LAB_COUNT") ? atoi(getenv("LAB_COUNT")) : 1; for (int i = 0; i < n; i++) put_listing(node, n == 1 ? l : std::string(l) + "-" + std::to_string(i)); }
    std::thread run([&] { node.run(); });
    std::thread stat([&] { int last = -1, seen = 0; auto t0 = std::chrono::steady_clock::now();
        auto sec = [&] { return std::chrono::duration_cast<std::chrono::seconds>(std::chrono::steady_clock::now() - t0).count(); };
        while (node.is_running()) {
            int n = node.get_peer_count(); if (n != last) { std::cout << "LAB peers " << n << " at " << sec() << "s" << std::endl; last = n; }
            // what Backend::getListings() does: read the keys from "mappings", then ask the node for each value
            int l = db->get_integer_params("SELECT COUNT(DISTINCT key) FROM mappings WHERE content = ?1", { "listing" });
            if (l != seen) { seen = l; std::cout << "LAB listings " << l << " at " << sec() << "s" << std::endl; }
            if (std::filesystem::exists("get")) { std::filesystem::remove("get");
                std::string k = db->get_text_params("SELECT key FROM mappings WHERE content = ?1 LIMIT 1", { "listing" });
                std::string v = k.empty() ? "" : node.send_get(k); std::cout << "LAB get " << (k.empty() ? "NO KEY" : v.empty() ? "EMPTY" : "OK") << std::endl; }
            if (std::filesystem::exists("new")) { std::string id; { std::ifstream f("new"); f >> id; } std::filesystem::remove("new"); put_listing(node, id.empty() ? "late-item" : id);
                std::cout << "LAB rows " << db->get_integer("SELECT COUNT(*) FROM mappings") << std::endl; }
            std::this_thread::sleep_for(std::chrono::milliseconds(200)); } });
    if (!node.is_hardcoded()) { JOIN; std::cout << "LAB join returned" << std::endl; }
    run.join(); stat.join(); std::cout << "LAB endrows " << db->get_integer("SELECT COUNT(*) FROM (SELECT DISTINCT search_term,key FROM mappings)") << " distinct of " << db->get_integer("SELECT COUNT(*) FROM mappings") << std::endl; std::cout << "LAB exit" << std::endl;
}
