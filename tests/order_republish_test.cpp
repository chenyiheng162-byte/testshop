// c++ -std=c++17 -Isrc -Iexternal/json/single_include tests/order_republish_test.cpp -o order_republish_test
#include "core/protocol/p2p/order_republish.hpp"

#include <map>
#include <stdexcept>
#include <string>
#include <vector>

using std::string;
using neroshop::detail::OrderRepublish;

struct LocalNode {
    bool running = true, stop_when_reading = false;
    int reads = 0;
    std::map<string, string> cache, ram;
    std::vector<std::pair<string, string>> sent;

    bool is_running() const { return running; }
    string get_cached(const string& key) {
        ++reads;
        if (stop_when_reading) running = false;
        return cache[key];
    }
    string get(const string& key) { return ram[key]; }
};

static void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

int main() {
    const auto expired = [](const string& date) { return date <= "2026-12-27T00:00:00Z"; };
    const string a(64, 'a'), b(64, 'b'), c(64, 'c');
    const string order = R"({"metadata":"order","id":"A","items":[{"seller_id":"shop"}]})";
    auto with_date = [&](const string& date) {
        auto json = nlohmann::json::parse(order);
        json["expiration_date"] = date;
        return json.dump();
    };

    LocalNode node;
    const auto publish = [&](const string& key, const string& value) { node.sent.emplace_back(key, value); };
    node.cache = {{a, order}, {b, order}};
    node.ram[c] = order; // A foreign replica is not part of the local cache.
    OrderRepublish pending({a, b});
    pending.step(node, expired, publish);
    check(node.sent.size() == 1 && node.sent[0].first == a, "one order per tick");

    node.cache[b] = with_date("2027-12-31T23:59:59Z");
    node.ram[b] = node.cache[b]; // Another peer already gave us an identical copy.
    pending.step(node, expired, publish);
    check(node.sent.size() == 2 && node.sent[1] == std::make_pair(b, node.cache[b]), "read current value");
    pending.step(node, expired, publish);
    check(node.sent.size() == 2, "do not repeat the pass after reconnect");

    node.sent.clear();
    for (const string& value : std::vector<string>{
        "", "not JSON", "[]", R"({"metadata":"listing","id":"A","items":[{"seller_id":"shop"}]})",
        R"({"metadata":"message"})", R"({"metadata":"order","id":"A","items":[{}]})",
        R"({"metadata":"order","id":"A","items":[{"seller_id":"shop"},{"seller_id":42}]})",
        R"({"metadata":"order"})", R"({"metadata":"order","id":"A","items":[{"seller_id":"shop"}],"expiration_date":42})",
        with_date("2026-12-27T00:00:00Z"), with_date("2099-xx")
    }) {
        node.cache[a] = value;
        OrderRepublish({a}).step(node, expired, publish);
    }
    check(node.sent.empty(), "deleted, invalid, expired or unrelated data");
    node.cache[a] = order;
    node.ram[a] = with_date("2028-01-01T00:00:00Z");
    OrderRepublish({a}).step(node, expired, publish);
    check(node.sent.empty(), "do not overwrite a different in-memory value");
    for (const string& key : {string("short"), string(64, 'x')}) {
        node.cache[key] = order;
        OrderRepublish({key}).step(node, expired, publish);
    }
    check(node.sent.empty(), "invalid key");
    node.stop_when_reading = true;
    const int reads = node.reads;
    OrderRepublish stopping({b, a});
    stopping.step(node, expired, publish);
    stopping.step(node, expired, publish);
    check(!node.running && node.sent.empty() && node.reads == reads + 1, "shutdown during cache read");
}
