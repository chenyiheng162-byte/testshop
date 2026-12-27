#pragma once

#include "node.hpp"
#include "routing_table.hpp"

#include <map>
#include <utility>

namespace neroshop {

// Keyed by the full XOR distance, so rediscovering a peer cannot reset its
// state. Only the closest width non-failed contacts need to answer.
class Lookup {
public:
    explicit Lookup(size_t width) : width(width) {}

    void add(const xor_id& distance, Peer peer) {
        candidates.try_emplace(distance, Contact{std::move(peer)});
    }

    std::vector<Peer> next(size_t count) {
        std::vector<Peer> batch;
        size_t remaining = width;
        for (auto& [distance, contact] : candidates) {
            if (!remaining || !count || pending >= parallelism) break;
            if (contact.state == Failed) continue;
            --remaining;
            if (contact.state != Unseen) continue;
            contact.state = Waiting;
            ++pending;
            --count;
            batch.push_back(contact.peer);
        }
        return batch;
    }

    void finish(const xor_id& distance, bool answered) {
        auto it = candidates.find(distance);
        if (it == candidates.end() || it->second.state != Waiting) return;
        it->second.state = answered ? Answered : Failed;
        --pending;
    }

    bool converged() const {
        size_t remaining = width;
        for (const auto& [distance, contact] : candidates) {
            if (!remaining) break;
            if (contact.state == Failed) continue;
            if (contact.state != Answered) return false;
            --remaining;
        }
        return true;
    }

    std::vector<Peer> closest() const {
        std::vector<Peer> result;
        for (const auto& [distance, contact] : candidates) {
            if (result.size() == width) break;
            if (contact.state == Answered) result.push_back(contact.peer);
        }
        return result;
    }

    static constexpr size_t parallelism = 3;

private:
    enum State { Unseen, Waiting, Answered, Failed };
    struct Contact {
        Peer peer;
        State state = Unseen;
    };
    size_t width;
    size_t pending = 0;
    std::map<xor_id, Contact> candidates;
};

}
