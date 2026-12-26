// Keys that strangers add to a seller's list must not keep real orders away. The clock is simulated.

#include "core/market/order_inbox.hpp"

#include <cstdio>
#include <set>

using namespace neroshop;
using std::chrono::seconds;

static int failures = 0;
#define CHECK(condition) do { if(!(condition)) { std::printf("FAIL line %d: %s\n", __LINE__, #condition); failures++; } } while(0)

int main() {
    OrderInbox::Time now {};
    int calls = 0;
    std::set<std::string> there { "real" };
    const auto get = [&](const std::string& key) -> std::string {
        ++calls;
        if(there.count(key)) return "value of " + key;
        now += seconds(5); // the timeout of the daemon connection
        return "";
    };
    OrderInbox inbox([&] { return now; });
    std::vector<std::string> keys;
    for(int i = 0; i < 100; i++) keys.push_back("dead " + std::to_string(i)); // all of them before the real one
    keys.push_back("real");

    int rounds = 0;
    bool found = false;
    while(!found && rounds < 1000) {
        const auto start = now;
        found = !inbox.collect(keys, get, seconds(10)).empty();
        CHECK(now - start <= seconds(15)); // the budget and one request
        rounds++;
        now += seconds(1);
    }
    CHECK(found && rounds <= 51);
    std::printf("the real order after %d dead keys: call %d\n", 100, rounds);

    calls = 0;
    for(int i = 0; i < 3; i++) {
        const auto orders = inbox.collect({ "real" }, get, seconds(10));
        CHECK(orders.size() == 1 && orders[0].first == "real" && orders[0].second == "value of real");
    }
    CHECK(calls == 0); // downloaded once

    CHECK(inbox.collect({ "late" }, get, seconds(10)).empty());
    there.insert("late");
    CHECK(inbox.collect({ "late" }, get, seconds(10)).empty()); // waits
    now += seconds(15);
    CHECK(inbox.collect({ "late" }, get, seconds(10)).size() == 1);

    std::printf(failures ? "%d check(s) failed\n" : "all order_inbox checks passed\n", failures);
    return failures ? 1 : 0;
}
