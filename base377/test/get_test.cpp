// The real send_get(), send_get_providers(), send_queries() and provider functions out of node.cpp, against a simulated network
#include "sim.hpp"
using namespace std::chrono_literals;
template <class... A> void log_info(A&&...) {}
template <class... A> void log_debug(A&&...) {}
template <class... A> void log_warn(A&&...) {}
template <class... A> void log_error(A&&...) {}
const char* color_reset = "";
namespace neroshop {
#include "tid.inc"
#include "body.inc"
}
using namespace neroshop;
static int failures = 0;
#define CHECK(name, c) do { bool passed_ = (c); std::printf("%s %s\n", passed_ ? "PASS" : "FAIL", name); failures += !passed_; } while (0)
static double timed(Node& n, std::string& v) { auto t = Clock::now(); v = n.send_get("k"); return std::chrono::duration<double>(Clock::now() - t).count(); }

int main(int argc, char** argv) {
    std::cerr.rdbuf(nullptr);
    std::string v;
    if (argc > 1) { // timings with the real 5 s timeout
        auto run = [&](const char* name, auto setup) { Node n; setup(n); double t = timed(n, v); std::printf("%-66s %6.2f s  %-7s %2d requests\n", name, t, v.empty() ? "nothing" : "found", n.sent.load()); std::fflush(stdout); };
        run("1 provider, answers in 0.8 s", [](Node& n) { n.give("a", {800}); });
        run("2 dead providers, then one that answers in 0.8 s", [](Node& n) { n.give("a", {0, 0}); n.give("b", {0, 0}); n.give("c", {800}); });
        run("providers answering in 4 s, 2 s and 0.3 s", [](Node& n) { n.give("a", {4000}); n.give("b", {2000}); n.give("c", {300}); });
        run("dead provider; 8 nodes asked (2 dead), one knows a live one", [](Node& n) { n.give("a", {0, 0}); for (int i = 0; i < 8; i++) n.know("n" + std::to_string(i), {700, i < 2 ? '\0' : 'v', 0, i == 5 ? std::vector<std::string>{"z"} : std::vector<std::string>{}}); n.sim["z"] = {800}; });
        run("3 providers reply \"Key not found\" in 0.8 s, 4 nodes know none", [](Node& n) { for (auto a : {"a", "b", "c"}) n.give(a, {800, 'e'}); for (int i = 0; i < 4; i++) n.know("n" + std::to_string(i), {700}); });
        run("nobody has it: 3 dead providers, 6 dead nodes", [](Node& n) { for (auto a : {"a", "b", "c"}) n.give(a, {0, 0}); for (int i = 0; i < 6; i++) n.know("n" + std::to_string(i), {0, 0}); });
        return 0;
    }
    { Node n; n.give("a", {0, 0}); n.give("b", {30}); double t = timed(n, v); CHECK("a dead provider does not delay a live one", v == "listing" && t < TIMEOUT / 2000.0); CHECK("the dead one is still a provider", n.get_providers("k").size() == 2); CHECK("nothing is left in pending_requests", n.pending_requests.empty()); CHECK("a provider we did not wait for is not counted as silent", n.unanswered.empty()); }
    { Node n; n.give("a", {60, 'v', 150}); n.give("b", {10}); timed(n, v); std::this_thread::sleep_for(300ms); CHECK("late reply of a slow connection is ignored", v == "listing" && n.pending_requests.empty()); }
    { Node n; n.give("a", {60, 'v', 200}); n.give("b", {10}); timed(n, v); CHECK("destroying the node while a request is still connecting", v == "listing"); }
    { Node n; for (int i = 0; i < 12; i++) n.give("p" + std::to_string(i), {0, 'x', 20}); double t = timed(n, v); CHECK("never more than 4 at once", v.empty() && n.most == 4 && n.sent == 12); CHECK("requests that cannot be sent do not cost a timeout", t < TIMEOUT / 1000.0); CHECK("... and the providers are kept", n.get_providers("k").size() == 12); }
    { Node n; n.give("a", {10, 'b'}); n.give("b", {40}); timed(n, v); CHECK("an expired value is skipped", v == "listing"); }
    { Node n; n.give("a", {10, 'e'}); n.give("b", {200}); timed(n, v); CHECK("\"Key not found\": next one is used, provider removed", v == "listing" && n.get_providers("k").size() == 1); }
    { Node n; n.give("a", {10, 'e'}); timed(n, v); CHECK("everyone says \"Key not found\": key may be removed", v.empty() && n.failed_gets["k"].count >= NEROSHOP_DHT_MAX_FAILED_GETS); }
    { Node n; n.give("a", {0, 0}); n.know("n1", {10, 'v', 0, {"a", "z"}}); n.know("n2", {10, 'v', 0, {"z"}}); n.sim["z"] = {10}; timed(n, v); CHECK("found through another node; the silent one is asked once", v == "listing" && n.sent == 4 && n.unanswered["a"].count == 1); }
    { Node n; n.know("n1", {0, 0}); n.know("n2", {10}); timed(n, v); CHECK("silent node gets a failed check, the other does not", n.closest[0]->check_counter == 1 && n.closest[1]->check_counter == 0); }
    { Node n; for (int i = 0; i < 4; i++) n.give("p" + std::to_string(i), {5}); std::vector<std::thread> t; std::atomic<int> good{0}; for (int i = 0; i < 40; i++) t.emplace_back([&] { good += n.send_get("k") == "listing"; }); for (auto& x : t) x.join(); CHECK("40 gets at the same time", good == 40 && n.pending_requests.empty() && n.most <= NEROSHOP_DHT_QUERY_THREADS); }
    std::printf("%d failed\n", failures);
    return failures != 0;
}
