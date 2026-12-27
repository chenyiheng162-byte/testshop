#pragma once

#include <ctime>
#include <deque>
#include <iomanip>
#include <iterator>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

namespace neroshop::detail {

// The local cache survives a restart. Peers' in-memory copies may not.
// Keep one pass across reconnects and fetch each value only when needed.
class OrderRepublish {
    std::deque<std::string> keys;

public:
    explicit OrderRepublish(std::vector<std::string> snapshot)
        : keys(std::make_move_iterator(snapshot.begin()), std::make_move_iterator(snapshot.end())) {}

    template<class LocalNode, class IsExpired, class Publish>
    void step(LocalNode& node, IsExpired expired, Publish publish) {
        if (keys.empty() || !node.is_running()) return;
        auto key = std::move(keys.front());
        keys.pop_front();
        if (key.size() != 64 || key.find_first_not_of("0123456789abcdefABCDEF") != std::string::npos) return;

        const std::string value = node.get_cached(key);
        if (value.empty()) return; // Deleted since startup

        // validate() can delete by key. A stale snapshot must never remove a newer value.
        auto record = nlohmann::json::parse(value, nullptr, false);
        if (!record.is_object() || record["metadata"] != "order" ||
            !record["id"].is_string() || record["id"] == "" ||
            !record["items"].is_array() || record["items"].empty()) return;
        for (const auto& item : record["items"]) {
            if (!item.is_object() || !item.contains("seller_id") ||
                !item["seller_id"].is_string() || item["seller_id"] == "") return;
        }
        if (record.contains("expiration_date")) {
            if (!record["expiration_date"].is_string()) return;
            const auto date = record["expiration_date"].get<std::string>();
            std::tm tm{};
            std::istringstream input(date);
            if (date.size() != 20 || !(input >> std::get_time(&tm, "%Y-%m-%dT%H:%M:%SZ")) || expired(date)) return;
        }

        const auto current = node.get(key);
        if (!current.empty() && current != value) return;
        if (node.is_running()) publish(key, value);
    }
};

}
