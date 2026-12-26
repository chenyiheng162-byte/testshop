#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <future>
#include <iostream>
#include <map>
#include <mutex>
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
    void provider_answered(const std::string&);
#endif
    std::unordered_map<std::string, std::promise<std::vector<uint8_t>>> pending_requests;
    std::mutex pending_mutex;

    // the simulated seller
    char mode = 'v';   // 'v' answers, 'e' says "Key not found", 0 silent
    int asked = 0;

    std::string get_id() const { return "me"; }
    std::string get(const std::string& k) const { return data.at(k); }
    bool has_key_cached(const std::string&) const { return false; }
    std::string get_cached(const std::string&) { return ""; }
    bool validate(const std::string&, const std::string&) { return true; }
    void send_query(const std::string&, uint16_t, const std::vector<uint8_t>&) {
        ++asked;
        if (mode) { std::scoped_lock l(pending_mutex); for (auto& p : pending_requests) p.second.set_value({(uint8_t)mode}); pending_requests.clear(); }
    }
    // As after a timeout in the real node: the seller is Inactive, so nobody else is asked.
    std::deque<Peer> send_get_providers(const std::string&) { return {}; }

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
    std::printf("%d failed\n", failures);
    return failures ? 1 : 0;
}
