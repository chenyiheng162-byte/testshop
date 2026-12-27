// c++ -std=c++17 tests/lookup_test.cpp -o lookup_test && ./lookup_test
#include "../src/core/protocol/p2p/lookup.hpp"

#include <cstdint>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using neroshop::Lookup;
using neroshop::Peer;
using neroshop::xor_id;
using Peers = std::vector<uint16_t>;
using Network = std::map<uint16_t, Peers>;

void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

// Each fake peer's port is also its XOR distance from the key.
xor_id distance(uint16_t port) {
    xor_id d{};
    d[d.size() - 2] = port >> 8;
    d.back() = port & 0xff;
    return d;
}

void add(Lookup& lookup, uint16_t port) {
    Peer peer{};
    peer.address = std::to_string(port);
    peer.port = port;
    lookup.add(distance(port), peer);
}

Peers ports(const std::vector<Peer>& peers) {
    Peers result;
    for (const auto& peer : peers) result.push_back(peer.port);
    return result;
}

Peers find(const Peers& local, const Network& replies) {
    Lookup lookup(3);
    for (auto port : local) add(lookup, port);
    std::set<uint16_t> asked;
    for (;;) {
        auto batch = lookup.next(3);
        if (batch.empty()) return ports(lookup.closest());
        for (const auto& peer : batch) {
            require(asked.insert(peer.port).second, "queried a peer twice");
            lookup.finish(distance(peer.port), true);
            auto reply = replies.find(peer.port);
            if (reply != replies.end()) {
                for (auto port : reply->second) add(lookup, port);
            }
        }
    }
}

void disjoint_tables() {
    const Peers writer{60, 61, 62}, reader{70, 71, 72};
    auto can_read = [](const Peers& replicas, const Peers& contacts) {
        std::set<uint16_t> stored(replicas.begin(), replicas.end());
        for (auto port : contacts) if (stored.count(port)) return true;
        return false;
    };
    require(!can_read(writer, reader), "local-only lookup should miss all three replicas");

    const Network replies{
        {60, {20, 21}}, {71, {22, 20}}, {20, {10, 20}}, {10, {3, 1, 2, 2}},
        {1, {10}}, {2, {3, 1}}
    };
    auto replicas = find(writer, replies);
    require(replicas == Peers{1, 2, 3}, "writer missed the closest replicas");
    auto contacts = find(reader, replies);
    require(can_read(replicas, contacts), "reader missed every replica");
    require(contacts == replicas, "reader and writer did not converge");
}

void out_of_order_replies() {
    Lookup lookup(3);
    for (auto port : {257, 256, 255, 254}) add(lookup, port);
    require(ports(lookup.next(3)) == Peers{254, 255, 256}, "wrong XOR order");
    require(lookup.next(3).empty(), "sent more than three probes at once");
    require(lookup.closest().empty(), "accepted an unanswered peer");

    lookup.finish(distance(256), false);
    add(lookup, 256);
    require(ports(lookup.next(3)) == Peers{257}, "did not replace the timed-out peer");
    add(lookup, 257);
    require(lookup.next(3).empty(), "retried a pending peer");
    lookup.finish(distance(255), true);
    add(lookup, 3);
    add(lookup, 4);
    require(ports(lookup.next(3)) == Peers{3}, "did not refill exactly one free slot");
    lookup.finish(distance(3), true);
    require(ports(lookup.next(3)) == Peers{4}, "waited for a slower peer");
    lookup.finish(distance(4), true);
    add(lookup, 300);
    require(lookup.next(3).empty(), "queried beyond a pending closer peer");
    require(ports(lookup.closest()) == Peers{3, 4, 255}, "lost the last confirmed peer");
    require(!lookup.converged(), "ignored a nearer pending peer");
    lookup.finish(distance(254), true);
    require(lookup.converged(), "waited for a displaced peer");
    require(lookup.next(3).empty(), "continued beyond the nearest three");
    require(ports(lookup.closest()) == Peers{3, 4, 254}, "wrong final contacts");
}

void request_budget() {
    Lookup lookup(5);
    for (auto port : {1, 2, 3, 4, 5}) add(lookup, port);
    require(lookup.next(0).empty(), "sent a probe without a budget");
    require(ports(lookup.next(1)) == Peers{1}, "exceeded the remaining budget");
    require(ports(lookup.next(5)) == Peers{2, 3}, "exceeded the parallelism limit");
}
}

int main() {
    try {
        disjoint_tables();
        out_of_order_replies();
        request_budget();
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
