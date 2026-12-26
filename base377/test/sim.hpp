// The simulated network: every peer has its own delay, and may be silent, answer "Key not found" or be slow to connect to
#pragma once
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <functional>
#include <future>
#include <iomanip>
#include <iostream>
#include <map>
#include <mutex>
#include <random>
#include <set>
#include <shared_mutex>
#include <sstream>
#include <thread>
#include <unordered_map>
#include "message.pb.h"
#include "thread_pool.hpp"
#ifndef TIMEOUT
#define TIMEOUT 5000
#endif
using Clock = std::chrono::steady_clock;
namespace neroshop {
#ifndef REAL_CONFIG
constexpr int NEROSHOP_DHT_RECV_TIMEOUT = TIMEOUT, NEROSHOP_DHT_MAX_HEALTH_CHECKS = 3, NEROSHOP_DHT_MAX_FAILED_GETS = 20, NEROSHOP_DHT_MAX_CLOSEST_NODES = 20;
constexpr int NEROSHOP_DHT_MAX_PARALLEL_QUERIES = 4, NEROSHOP_DHT_QUERY_THREADS = 16;
constexpr std::chrono::seconds NEROSHOP_DHT_PROVIDER_GRACE_PERIOD{600};
constexpr std::chrono::minutes NEROSHOP_DHT_MAX_GET_DELAY{32};
constexpr const char* NEROSHOP_DHT_VERSION = "t";
#endif
enum class NodeStatus { Dead, Inactive, Active };
struct TorManager { int get_bootstrap_progress() const { return 100; } };
struct Peer { std::string address; uint16_t port; std::string id; NodeStatus status = NodeStatus::Active; int distance = 0; };
enum class QueryResult { Replied, TimedOut, Failed };
struct SimPeer { int delay = 50; char mode = 'v'; int connect = 0; std::vector<std::string> providers; }; // 'v' value, 'b' bad value, 'e' error, 0 silent, 'x' cannot send
struct Node {
    std::string address; std::atomic<int> check_counter{0};
    std::string get_address() const { return address; } uint16_t get_port() const { return 1; }
    NodeStatus get_status() const { return NodeStatus::Active; }
    std::unordered_map<std::string, std::string> data;
    std::unordered_map<std::string, std::deque<Peer>> providers; mutable std::shared_mutex providers_mutex;
    struct Unanswered { int count = 0; Clock::time_point since; }; std::unordered_map<std::string, Unanswered> unanswered;
    struct FailedGet { int count = 0; Clock::time_point retry_at; std::set<std::string> silent; }; std::unordered_map<std::string, FailedGet> failed_gets; mutable std::mutex failed_gets_mutex;
    std::unordered_map<std::string, std::promise<std::vector<uint8_t>>> pending_requests; std::mutex pending_mutex;
    int get_active_peer_count() const { return 1; } std::string get_id() const { return "me"; }
    std::string get(const std::string& k) const { return data.at(k); } bool has_key(const std::string& k) const { return data.count(k); }
    bool has_key_cached(const std::string&) const { return false; } std::string get_cached(const std::string&) { return ""; }
    bool validate(const std::string&, const std::string& v) { return v.compare(0, 7, "listing") == 0; }
    // --- only used by protobuf_process() and ipc_server()
    std::atomic<bool> running{true}; std::set<std::string> removed; std::mutex rm;
    bool is_running() const { return running; } static bool is_hardcoded() { return false; } void republish_once() { republished = true; } std::atomic<bool> republished{false};
    int get_peer_count() const { return 1; } int get_idle_peer_count() const { return 0; } int get_data_count() const { return data.size(); } int get_data_ram_usage() const { return 0; }
    static std::string get_network_type_as_string() { return "sim"; } std::shared_ptr<TorManager> get_tor_manager() const { return nullptr; } std::vector<Peer> get_peers() const { return {}; }
    int send_put(const std::string&, const std::string&) { return 0; } bool store(const std::string& k, const std::string& v) { data[k] = v; return true; } int cache(const std::string&, const std::string&) { return 0; }
    void map(const std::string&, const std::string&) {} bool remove(const std::string& k) { return data.erase(k); } bool remove_all() { return true; } static bool is_value_publishable(const std::string&) { return true; }
    bool is_lost(const std::string& k) { std::scoped_lock l(rm); removed.insert(k); return false; } // called for every "remove" of a key we do not hold
    std::vector<std::shared_ptr<Node>> closest;
    std::vector<std::shared_ptr<Node>> find_node(const std::string&, int) const { return closest; }
    // --- simulated network
    std::map<std::string, SimPeer> sim; std::atomic<int> sent{0}, busy{0}, most{0}; std::mutex tm; std::vector<std::thread> net;
    void send_query(const std::string& to, uint16_t, const std::vector<uint8_t>& bytes) {
        ++sent; SimPeer p = sim.at(to); DhtMessage q; assert(q.ParseFromArray(bytes.data(), bytes.size()));
        int b = ++busy; for (int m = most; b > m && !most.compare_exchange_weak(m, b);) {}
        struct D { std::atomic<int>& n; ~D() { --n; } } d{busy};
        std::this_thread::sleep_for(std::chrono::milliseconds(p.connect));
        if (p.mode == 'x') throw std::runtime_error("cannot send");
        if (!p.mode) return;
        DhtMessage r; std::string tid = q.query().tid();
#ifdef NO_ERROR_TID
        if (p.mode == 'e') return; // such a reply had no tid, so nobody was waiting for it
#endif
        if (q.query().query() == "get_providers") { r.mutable_response()->set_tid(tid); for (auto& a : p.providers) { auto* n = r.mutable_response()->mutable_response()->add_nodes(); n->set_address(a); n->set_port(1); } }
        else if (p.mode == 'e') { r.mutable_error()->set_message("Key not found"); r.mutable_error()->set_tid(tid); }
        else (*r.mutable_response()->mutable_response()->mutable_data())["value"] = p.mode == 'v' ? (q.query().args().at("key") == "k" ? "listing" : "listing " + q.query().args().at("key")) : "expired";
        std::vector<uint8_t> out(r.ByteSizeLong()); r.SerializeToArray(out.data(), out.size());
        std::scoped_lock l(tm);
        net.emplace_back([this, tid, out, p] { std::this_thread::sleep_for(std::chrono::milliseconds(p.delay)); std::scoped_lock l(pending_mutex); auto it = pending_requests.find(tid); if (it != pending_requests.end()) { it->second.set_value(out); pending_requests.erase(it); } });
    }
    void add_provider(const std::string&, const Peer&); void remove_provider(const std::string&, const std::string&, uint16_t); std::deque<Peer> get_providers(const std::string&) const;
    void provider_unanswered(const std::string&, const Peer&); void heard_from(const std::string&);
    std::string send_get(const std::string&); std::deque<Peer> send_get_providers(const std::string&);
    void send_queries(const Query&, const std::deque<Peer>&, const std::function<bool(size_t, QueryResult, const DhtMessage&)>&);
    std::unique_ptr<ThreadPool> query_pool = std::make_unique<ThreadPool>(NEROSHOP_DHT_QUERY_THREADS);
    void give(const std::string& a, SimPeer p, const std::string& k = "k") { sim[a] = p; add_provider(k, {a, 1}); }
    void know(const std::string& a, SimPeer p) { sim[a] = p; auto n = std::make_shared<Node>(); n->address = a; closest.push_back(n); }
    ~Node() { query_pool.reset(); for (auto& t : net) t.join(); }
};
}
