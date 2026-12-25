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
#include "core/protocol/transport/server.hpp"
#include "core/tools/logger.hpp"
#include <thread>
#include <cstdlib>
#ifndef JOIN
#define JOIN node.join()
#endif
using namespace neroshop;
namespace neroshop::timestamp { bool is_expired(const std::string&) { return false; }
std::string get_most_recent_timestamp(const std::string& a, const std::string& b) { return a > b ? a : b; } }
static void put_listing(Node& node, const std::string& id, char sig = 'x') {
    nlohmann::json j; j["metadata"] = "listing"; j["id"] = id; j["seller_id"] = "seller"; j["signature"] = "Sig" + std::string(90, sig);
    j["product"]["id"] = id; j["product"]["name"] = (sig == 'x' ? "test item " : "edited item ") + id;
    neroshop::DhtMessage m; auto* q = m.mutable_query(); q->set_query("put"); q->set_version(NEROSHOP_DHT_VERSION);
    (*q->mutable_args())["key"] = crypto::sha3_256(id); (*q->mutable_args())["value"] = j.dump();
    std::vector<uint8_t> b(m.ByteSizeLong()); m.SerializeToArray(b.data(), b.size());
    auto t = std::chrono::steady_clock::now();
    auto r = rpc::protobuf_process(b, node, true); neroshop::DhtMessage a; a.ParseFromArray(r.data(), r.size());
    std::cout << "LAB put " << id << (a.has_error() ? " ERROR " + a.error().message() : " ok") << " in " << std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t).count() << "ms" << std::endl;
}
// ---- copied from src/daemon/main.cpp
void ipc_server(Node& node) {
    // Prevent seed node from being accepted by IPC server 
    // since its only meant to act as an initial contact point for new nodes joining the network
    if (node.is_hardcoded()) {
        neroshop::log_info("Seed node is not allowed to use the local IPC server. Please start another daemon instance to interact with the GUI or CLI");
        return;
    }
    
    Server server("127.0.0.1", NEROSHOP_IPC_DEFAULT_PORT);
    server.listen();
    
    while (node.is_running()) {
        if(server.accept()) { // ONLY accepts a single client
            while (node.is_running()) { // Keep accepting messages from the client until running is false
                std::vector<uint8_t> request;
                // wait for incoming message from client
                int recv_size = server.receive(request);
                if (recv_size == -1) {
                    if (errno == EAGAIN || errno == EWOULDBLOCK) {
                        // No data available right now, continue to the next loop iteration
                        continue;
                    }
                }
                if (recv_size == 0) {
                    // Republish data before exiting (or in case of client app crashes)
                    node.republish_once();
                    // Send signal to stop both DHT and IPC servers
                    raise(SIGINT);
                    // Connection closed by client, break out of loop (so we don't process invalid bytes)
                    break;
                }
                std::vector<uint8_t> response;
                {
                    // Perform both read and write operations on the node object (Node should be thread-safe internally)
                    #if defined(NEROSHOP_USE_MSGPACK)
                    response = neroshop::rpc::msgpack_process(request, node, true);
                    #elif defined(NEROSHOP_USE_PROTOBUF)
                    response = neroshop::rpc::protobuf_process(request, node, true);
                    #else
                    #error "Serialization backend not defined"
                    #endif
                }      
                // Send response to client
                server.send(response);
            }
        }
    }  
    // Close the server socket before exiting // TODO: implement SIGINT (Ctrl+C)
    neroshop::log_info("[ipc_server] Closing local IPC server");
    server.close();
}
// ----
int main(int, char** argv) {
    setvbuf(stdout, nullptr, _IOLBF, 0);
    std::filesystem::create_directories(get_default_database_path());
    auto* db = neroshop::get_database();
    if (!db->table_exists("mappings")) db->execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content);");
    auto tm = std::make_shared<TorManager>(static_cast<uint16_t>(atoi(argv[1])));
    tm->start_tor();
    Node node(NetworkType::Tor, tm);
    std::cout << "LAB up " << node.get_address() << ":" << node.get_port() << " seed=" << node.is_hardcoded() << std::endl;
    if (const char* l = getenv("LAB_LISTING")) put_listing(node, l);
    if (const char* n = getenv("LAB_N")) for (int i = 0; i < atoi(n); ++i) put_listing(node, "many-" + std::to_string(i));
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
            if (std::filesystem::exists("new")) { std::filesystem::remove("new"); put_listing(node, "late-item"); }
            if (std::filesystem::exists("edit")) { std::filesystem::remove("edit"); put_listing(node, "many-0", 'y'); }
            std::this_thread::sleep_for(std::chrono::milliseconds(200)); } });
    std::thread ipc; if (getenv("LAB_IPC")) ipc = std::thread([&] { ipc_server(node); });
    if (!node.is_hardcoded()) { JOIN; std::cout << "LAB join returned" << std::endl; }
    run.join(); stat.join(); if (ipc.joinable()) ipc.join(); std::cout << "LAB exit" << std::endl;
}
