#include <iostream>
#include <string>
#include <future>
#include <thread>
#include <shared_mutex>
#include "shutdown.hpp"
// neroshop
#include "../core/crypto/sha3.hpp"
#include "../core/protocol/p2p/node.hpp"
#include "../core/protocol/p2p/routing_table.hpp"
#include "../core/network/sam_client.hpp"
#include "../core/network/tor_manager.hpp"
#include "../core/protocol/transport/server.hpp"
#include "../core/protocol/rpc/json_rpc.hpp"
#include "../core/protocol/rpc/msgpack.hpp"
#include "../core/protocol/rpc/protobuf.hpp"
#include "../core/database/database.hpp"
#include "../core/tools/logger.hpp"
#include "../core/version.hpp"

#include "arguments.hpp"

using namespace neroshop;

//-----------------------------------------------------------------------------

std::mutex server_mutex;

//-----------------------------------------------------------------------------

std::string extract_json_payload(const std::string& request) {
    // Find the start of the JSON payload
    const std::string json_start = "\r\n\r\n";
    const auto json_pos = request.find(json_start);
    if (json_pos == std::string::npos) {
        // JSON payload not found
        return "";
    }
    // Extract the JSON payload
    const auto json_payload = request.substr(json_pos + json_start.size());
    return json_payload;
}

//-----------------------------------------------------------------------------

void rpc_server(const std::string& address) {
    // A request may still own the server when the listener stops.
    auto server = std::make_shared<Server>(address, NEROSHOP_RPC_DEFAULT_PORT);
    server->set_nonblocking(true);
    server->listen();
    
    while (daemon_shutdown::wait_for_input(server->get_socket())) {
        // Accept incoming connections and handle clients concurrently
        if(server->accept()) {
            std::thread request_thread([server]() {
                // Lock the server mutex
                std::lock_guard<std::mutex> lock(server_mutex);

                // Read json-rpc request object from client
                std::string request_object = server->read();

                // Extract JSON payload from request
                const std::string json_payload = extract_json_payload(request_object);

                std::stringstream http_response;

                // Process JSON-RPC request
                std::string response_object = "";
                if(neroshop::rpc::is_json_rpc(json_payload)) {
                    response_object = neroshop::rpc::json_process(json_payload);
                    http_response << "HTTP/1.1 200 OK\r\n";
                } else {
                    std::stringstream error_msg;
                    nlohmann::json error_obj;
                    error_obj["jsonrpc"] = "2.0";
                    error_obj["error"] = {};
                    error_obj["error"]["code"] = -32600;
                    error_obj["error"]["message"] = "Invalid Request";//error_obj["error"]["data"] = "Additional error information"; // may be ommited
                    error_obj["id"] = nullptr;
                    error_msg << error_obj.dump();
                    response_object = error_msg.str();
                    http_response << "HTTP/1.1 400 Bad Request\r\n";
                }

                // Build HTTP response string
                http_response << "Content-Type: application/json\r\n";
                http_response << "Content-Length: " << response_object.length() << "\r\n";
                http_response << "\r\n";
                http_response << response_object;

                // Send HTTP response to client
                server->write(http_response.str());
            });

            request_thread.detach();
        }
    }
    neroshop::log_info("[rpc_server] Closing RPC server");
    server->shutdown();
}

//-----------------------------------------------------------------------------

void ipc_session(Node& node, Client& client) {
    while (node.is_running() && client.is_connected()) { // Keep accepting messages from the client until running is false
        std::vector<uint8_t> request;
        // wait for incoming message from client
        if (client.receive(request, 500) < 0) continue; // No data available right now, or connection closed by client
        std::vector<uint8_t> response;
        // Perform both read and write operations on the node object (Node should be thread-safe internally)
        #if defined(NEROSHOP_USE_MSGPACK)
        response = neroshop::rpc::msgpack_process(request, node, true);
        #elif defined(NEROSHOP_USE_PROTOBUF)
        response = neroshop::rpc::protobuf_process(request, node, true);
        #else
        #error "Serialization backend not defined"
        #endif
        // Send response to client
        client.send(response);
    }
}

//-----------------------------------------------------------------------------

void ipc_server(Node& node, Server& server) {
    // Each connection has its own thread, so a slow "get" only holds up the connection that asked for it
    std::atomic<int> connections(0);
    bool had_client = false;
    auto last_connected = std::chrono::steady_clock::now();
    
    while (node.is_running()) {
        if (connections > 0) last_connected = std::chrono::steady_clock::now();
        // The client app was closed (or has crashed). It may only be replacing a connection, so wait a little
        if (had_client && std::chrono::steady_clock::now() - last_connected > std::chrono::seconds(2)) {
            // Republish data before exiting. That can take minutes, and an app that is opened again
            // in the meantime uses this daemon instead of starting another one, so then keep running
            const auto is_app_back = [&server]() {
#ifdef _WIN32
                WSAPOLLFD pfd{static_cast<SOCKET>(server.get_socket()), POLLIN, 0};
                return ::WSAPoll(&pfd, 1, 0) > 0 && (pfd.revents & POLLIN);
#else
                struct pollfd pfd = { server.get_socket(), POLLIN, 0 };
                return ::poll(&pfd, 1, 0) > 0 && (pfd.revents & POLLIN);
#endif
            };
            node.republish_once(is_app_back);
            if (is_app_back()) {
                had_client = false;
                continue;
            }
            // Send signal to stop both DHT and IPC servers
            raise(SIGINT);
            break;
        }
        if (connections >= NEROSHOP_IPC_MAX_CONNECTIONS) { // Others wait until one is closed
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
            continue;
        }
        if (sockets::wait(server.get_socket(), POLLIN, 500) <= 0 || !server.accept()) continue;
        had_client = true;
        ++connections;
        std::thread([&node, &connections, client = server.take_client()]() mutable {
            ipc_session(node, *client);
            client.reset();
            --connections; // Nothing after this line, since ipc_server() may return now
        }).detach();
    }
    while (connections > 0) std::this_thread::sleep_for(std::chrono::milliseconds(50)); // They use the node
    // Close the server socket before exiting // TODO: implement SIGINT (Ctrl+C)
    neroshop::log_info("[ipc_server] Closing local IPC server");
    server.close();
}

//-----------------------------------------------------------------------------

void dht_server(Node& node) {
    std::cout << "******************************************************\n";
    if(node.get_network_type() == NetworkType::I2P) {
        std::cout << "SAM Session ID: " << node.get_sam_client()->get_nickname() << "\n";
    }
    std::cout << "Node ID: " << node.get_id() << "\n";
    std::cout << "Address: " << node.get_address() << "\n";
    std::cout << "Port number: " << node.get_port() << "\n\n";
    std::cout << "******************************************************\n";
    // Start the DHT node's main loop in a separate thread
    std::thread run_thread([&]() {
        node.run();
    });

    // Join the DHT network
    if (!node.is_hardcoded()) {
        node.join_until_connected(); // A seed node cannot join the network
    }
    
    if(node.is_hardcoded()) {
        node.rebuild_routing_table();
    }

    run_thread.join(); // Wait for the run thread to finish
    
    neroshop::log_info("[dht_server] Closing DHT server");
}

//-----------------------------------------------------------------------------

int main(int argc, char** argv)
{
    daemon_shutdown::install();

    DaemonArguments args;
    if (auto code = parse_daemon_arguments(argc, argv, args, std::cout, std::cerr)) return *code;
    const auto& [network_type, socks_port, result] = args;
    const std::string ip_address = result.count("public") ? NEROSHOP_ANY_ADDRESS : NEROSHOP_LOOPBACK_ADDRESS;

    //-------------------------------------------------------
    // Older databases may never have cached a value. Prepare this file
    // before starting any IPC or DHT workers, including on a fresh install.
    db::Sqlite3 * database = neroshop::get_database();
    if(database->execute("CREATE TABLE IF NOT EXISTS hash_table("
                         "key TEXT, value TEXT, UNIQUE(key));") != SQLITE_OK) {
        throw std::runtime_error("Failed to initialize the local cache");
    }
    if(!database->table_exists("mappings")) { 
        database->execute("CREATE VIRTUAL TABLE mappings USING fts5(search_term, key, content, tokenize = \"porter unicode61 remove_diacritics 1 tokenchars '-_:'\");"); // 0=uses accent characters (diacritics) like é; default is 1
    }
    //-------------------------------------------------------
    // Start TorManager on same thread (blocking)
    // Note: Tor can be started regardless of the daemon's network type so that the GUI can always connect to Tor at port 9052. The GUI will also wait for tor to be ready before using it to proxy the clearnet
    auto tor_manager = std::make_shared<neroshop::TorManager>(socks_port);
    if((network_type == neroshop::NetworkType::Tor) || result.count("tor")) {
        try {
            tor_manager->start_tor(&daemon_shutdown::requested);
        } catch (const std::exception& e) {
            std::cerr << e.what() << "\n";
            return 1;
        }

        auto start = std::chrono::steady_clock::now();
        while (!daemon_shutdown::requested && !tor_manager->is_tor_ready() &&
               std::chrono::steady_clock::now() - start < std::chrono::seconds(15)) {
            std::this_thread::sleep_for(std::chrono::milliseconds(500));
            printf("Tor bootstrap progress: %d%%\n", tor_manager->get_bootstrap_progress());
        }
    }
    //-------------------------------------------------------
    if (daemon_shutdown::requested) return 0;
    neroshop::Node node(network_type, tor_manager);
    
    // Bind before starting any threads so a competing listener is a startup
    // error, not an uncaught exception in the IPC thread.
    std::unique_ptr<Server> ipc;
    std::thread ipc_thread;
    if (!node.is_hardcoded()) {
        try {
            ipc = std::make_unique<Server>("127.0.0.1", NEROSHOP_IPC_DEFAULT_PORT);
            if (!ipc->listen()) return 1;
        } catch (const std::exception& error) {
            std::cerr << "Cannot start local IPC server: " << error.what() << "\n";
            return 1;
        }
        ipc_thread = std::thread(ipc_server, std::ref(node), std::ref(*ipc));
    } else {
        neroshop::log_info("Seed node is not allowed to use the local IPC server. Please start another daemon instance to interact with the GUI or CLI");
    }
    std::thread dht_thread([&node]() { dht_server(node); }); // DHT communication for peer discovery and data storage
    std::thread rpc_thread;  // Declare the thread object // RPC communication for processing requests from outside clients (disabled by default)
    
    if(result.count("rpc")) {
        neroshop::log_info("RPC enabled, listening on port {} using JSON-RPC 2.0", NEROSHOP_RPC_DEFAULT_PORT);
        rpc_thread = std::thread(rpc_server, std::cref(ip_address));  // Initialize the thread object 
    }
    
    while (!daemon_shutdown::requested && node.is_running()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    daemon_shutdown::requested = true;
    node.stop_threads();

    // Wait for all threads to finish
    if (rpc_thread.joinable()) {
        rpc_thread.join();
    }
    if (ipc_thread.joinable()) ipc_thread.join();
    dht_thread.join();
    tor_manager->stop_tor(); // Only stops a process we started ourselves.
    
    return 0;
}
