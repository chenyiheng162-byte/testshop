#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <future>
#include <iostream>
#include <map>
#include <mutex>
#include <set>
#include <shared_mutex>
#include <string>
#include <unordered_map>
#include <vector>

struct FakeClock {
    using time_point = std::chrono::steady_clock::time_point;
    static time_point t;
    static time_point now() { return t; }
};
FakeClock::time_point FakeClock::t{};
template <class... A> void log_info(A&&...) {}
template <class... A> void log_debug(A&&...) {}
template <class... A> void log_warn(A&&...) {}
template <class... A> void log_error(A&&...) {}
const char* color_reset = "";

namespace neroshop {
constexpr int NEROSHOP_DHT_RECV_TIMEOUT = 1;
constexpr int NEROSHOP_DHT_MAX_HEALTH_CHECKS = 3;
constexpr std::chrono::seconds NEROSHOP_DHT_PROVIDER_GRACE_PERIOD{600};
constexpr const char* NEROSHOP_DHT_VERSION = "t";
constexpr int NEROSHOP_DHT_MAX_FAILED_GETS = 20;
constexpr std::chrono::minutes NEROSHOP_DHT_MAX_GET_DELAY{32};

struct Query {
    std::map<std::string, std::string> args;
    void set_query(const std::string&) {}
    void set_version(const std::string&) {}
    void set_tid(const std::string&) {}
    std::map<std::string, std::string>* mutable_args() { return &args; }
};
// First byte of a reply: 'v' = value, 'e' = "Key not found"
struct Payload { std::map<std::string, std::string> d; const std::map<std::string, std::string>& data() const { return d; } };
struct Response { Payload p; const Payload& response() const { return p; } };
struct DhtMessage {
    Query q; Response r; bool err = false;
    Query* mutable_query() { return &q; }
    size_t ByteSizeLong() { return 1; }
    void SerializeToArray(void*, size_t) {}
    bool ParseFromArray(const void* p, size_t n) { if (!n) return false; err = *(const char*)p == 'e'; if (!err) r.p.d["value"] = "listing"; return true; }
    bool has_error() const { return err; }
    bool has_response() const { return !err; }
    const Response& response() const { return r; }
};
static std::string generate_transaction_id() { static int n; return std::to_string(n++); }

struct Peer { std::string address; uint16_t port; };

struct Node {
    std::unordered_map<std::string, std::string> data;
    std::unordered_map<std::string, std::deque<Peer>> providers;
    mutable std::shared_mutex providers_mutex;
#ifdef FIXED
    struct Unanswered { int count = 0; FakeClock::time_point since; };
    std::unordered_map<std::string, Unanswered> unanswered;
    void provider_unanswered(const std::string&, const Peer&);
#ifdef COMBINED
    void heard_from(const std::string&);
#else
    void provider_answered(const std::string&);
#endif
#endif
#ifdef BACKOFF
    struct FailedGet { int count = 0; FakeClock::time_point retry_at; std::set<std::string> silent; };
    std::unordered_map<std::string, FailedGet> failed_gets;
    mutable std::mutex failed_gets_mutex;
    bool is_lost(const std::string&) const;
#endif
    int get_active_peer_count() const { return 1; }
    std::deque<Peer> known; // what other nodes answer to get_providers
    std::unordered_map<std::string, std::promise<std::vector<uint8_t>>> pending_requests;
    std::mutex pending_mutex;

    // the simulated seller
    char mode = 'v';   // 'v' answers, 'e' says "Key not found", 0 silent
    int asked = 0;
    std::map<std::string, char> modes; // per peer override of mode; 'x' = sending throws
    bool valid = true;

    std::string get_id() const { return "me"; }
    std::string get(const std::string& k) const { return data.at(k); }
    bool has_key_cached(const std::string&) const { return false; }
    std::string get_cached(const std::string&) { return ""; }
    bool validate(const std::string&, const std::string&) { return valid; }
    void send_query(const std::string& to, uint16_t, const std::vector<uint8_t>&) {
        ++asked;
        char mode = modes.count(to) ? modes[to] : this->mode;
        if (mode == 'x') throw std::runtime_error("cannot send");
        if (mode) { std::scoped_lock l(pending_mutex); for (auto& p : pending_requests) p.second.set_value({(uint8_t)mode}); pending_requests.clear(); }
    }
    // As after a timeout in the real node: the seller is Inactive, so nobody else is asked.
    std::deque<Peer> send_get_providers(const std::string&) { return known; }

    void add_provider(const std::string&, const Peer&);
    void remove_provider(const std::string&, const std::string&, uint16_t);
    std::deque<Peer> get_providers(const std::string&) const;
    std::string send_get(const std::string&);
};

#include "body.inc"
}

using neroshop::Node;
static int failures = 0;
#define CHECK(name, c) do { bool ok = (c); std::printf("%s %s\n", ok ? "PASS" : "FAIL", name); failures += !ok; } while (0)
static void wait(int s) { FakeClock::t += std::chrono::seconds(s); }
static const neroshop::Peer seller{"seller.onion", 50881};

int main() {
    { Node n; n.add_provider("k", seller);
      n.mode = 0; CHECK("silent seller: get fails", n.send_get("k").empty());
      n.mode = 'v'; wait(30); CHECK("one timeout, seller back 30 s later: get works", n.send_get("k") == "listing"); }
    { Node n; n.add_provider("k", seller); n.mode = 0;
      for (int i = 0; i < 5; ++i) { n.send_get("k"); wait(20); }
      CHECK("five quick timeouts: still kept", !n.get_providers("k").empty()); }
    { Node n; n.add_provider("k", seller); n.mode = 0;
      n.send_get("k"); wait(86400); n.send_get("k");
      CHECK("two timeouts a day apart: still kept", !n.get_providers("k").empty()); }
    { Node n; n.add_provider("k", seller); n.mode = 0;
      for (int i = 0; i < 3; ++i) { n.send_get("k"); wait(301); }
      CHECK("silent for 10 minutes, 3 tries: removed", n.get_providers("k").empty());
      int before = n.asked; n.send_get("k"); CHECK("removed seller is not asked again", n.asked == before); }
    { Node n; n.add_provider("k", seller);
      n.mode = 0; n.send_get("k"); wait(301); n.send_get("k"); wait(301);
      n.mode = 'v'; n.send_get("k"); n.mode = 0; n.send_get("k");
      CHECK("an answer resets the count", !n.get_providers("k").empty()); }
    { Node n; n.add_provider("k", seller);
      n.mode = 0; n.send_get("k"); wait(301); n.send_get("k"); wait(301);
      n.add_provider("k", seller); n.send_get("k");
      CHECK("announcing again resets the count", !n.get_providers("k").empty()); }
    { Node n; n.add_provider("k", seller); n.mode = 'e'; n.send_get("k");
      CHECK("\"Key not found\": removed at once", n.get_providers("k").empty()); }
    { Node n; n.add_provider("k", seller); n.add_provider("k", {"other.onion", 50881});
      n.mode = 0; n.send_get("k");
      CHECK("other sources are kept", n.get_providers("k").size() == 2); }
#ifdef COMBINED
    { Node n; n.add_provider("k", seller);                    // down for one minute, nothing heard from it
      n.mode = 0; n.send_get("k"); wait(30); n.send_get("k");
      wait(30); n.mode = 'v'; wait(30);
      CHECK("down 1 min: next try after the delay works", n.send_get("k") == "listing"); }
    { Node n; n.add_provider("k", seller);                    // down for one minute, then it pings
      n.mode = 0; n.send_get("k"); n.send_get("k"); wait(10);
      int before = n.asked; n.send_get("k");
      CHECK("during the delay the seller is not asked", n.asked == before);
      n.mode = 'v'; n.heard_from("seller.onion");
      CHECK("down 1 min, then heard from it: works at once", n.send_get("k") == "listing"); }
    { Node n; n.add_provider("k", seller); n.mode = 0;        // long outage, provider already dropped
      for (int i = 0; i < 8; ++i) { n.send_get("k"); wait(1920); }
      CHECK("long outage: provider dropped", n.get_providers("k").empty());
      n.send_get("k"); n.mode = 'v'; n.add_provider("k", seller);
      CHECK("announces again: works at once", n.send_get("k") == "listing"); }
    { Node n; n.add_provider("k", seller); n.known = {seller}; n.mode = 0;
      n.send_get("k");
      CHECK("one get asks a silent provider only once", n.asked == 1); }
    { Node n; n.add_provider("k", seller); n.mode = 0;        // gone for good, client asks every 30 s for a day
      int lost_at = -1;
      for (int t = 0; t < 86400; t += 30) { n.send_get("k"); if (lost_at < 0 && n.is_lost("k")) lost_at = t; wait(30); }
      std::printf("     lost after %d min, asked %d times in 24 h\n", lost_at / 60, n.asked);
      CHECK("gone for good: provider dropped", n.get_providers("k").empty());
      CHECK("gone for good: key may be removed after 6-9 h", lost_at > 6 * 3600 && lost_at < 9 * 3600); }
    { Node n; n.add_provider("k", seller); n.mode = 0; n.send_get("k"); n.send_get("k");
      n.heard_from("someone-else.onion"); int before = n.asked; n.send_get("k");
      CHECK("another peer does not reset the delay", n.asked == before); }
    { Node n; n.add_provider("k", seller); n.mode = 'e'; n.send_get("k");
      CHECK("delisted (\"Key not found\"): may be removed at once", n.is_lost("k")); }
    { Node n; n.add_provider("k", seller); n.valid = false; n.send_get("k");
      CHECK("expired or invalid value: may be removed at once", n.is_lost("k")); }
    { Node n; n.add_provider("k", seller); n.add_provider("k", {"other.onion", 50881});
      n.mode = 'e'; n.modes["seller.onion"] = 0; n.send_get("k");
      CHECK("not found elsewhere, seller silent: key stays", !n.is_lost("k")); }
    { Node n; n.add_provider("k", seller); n.add_provider("k", {"other.onion", 50881});
      n.mode = 'e'; n.modes["seller.onion"] = 'x'; n.send_get("k");
      CHECK("not found elsewhere, seller unreachable: key stays", !n.is_lost("k")); }
#endif
    std::printf("%d failed\n", failures);
    return failures ? 1 : 0;
}
