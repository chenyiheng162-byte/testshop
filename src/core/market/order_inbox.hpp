#pragma once

#ifndef ORDER_INBOX_HPP_NEROSHOP
#define ORDER_INBOX_HPP_NEROSHOP

#include "../crypto/sha3.hpp"

#include <algorithm>
#include <chrono>
#include <functional>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace neroshop {

// Downloads the orders behind a list of DHT keys. Anybody can add keys to such a list, also keys
// that lead nowhere and take seconds to fail. So every value is downloaded once, keys that failed
// come last and wait before they are tried again, and one call stops after `budget`.
class OrderInbox {
public:
    using Time = std::chrono::steady_clock::time_point;
    using Clock = std::function<Time()>;
    explicit OrderInbox(Clock clock = [] { return std::chrono::steady_clock::now(); }) : clock(std::move(clock)) {}

    // `get` returns an empty string if there is no value for the key
    std::vector<std::pair<std::string, std::string>> collect(std::vector<std::string> keys, const std::function<std::string(const std::string&)>& get,
        std::chrono::milliseconds budget) {
        if(values.size() > 5000) values.clear();
        if(misses.size() > 50000) misses.clear();
        const Time until = clock() + budget;
        const auto failed = [this](const std::string& key) { const auto it = misses.find(key); return it == misses.end() ? 0 : it->second.count; };
        std::stable_sort(keys.begin(), keys.end(), [&](const std::string& a, const std::string& b) { return failed(a) < failed(b); });
        std::vector<std::pair<std::string, std::string>> found;
        for(const auto& key : keys) {
            auto value = values.find(key);
            if(value == values.end()) {
                const auto miss = misses.find(key);
                if(clock() >= until || (miss != misses.end() && miss->second.retry > clock())) continue;
                std::string text = get(key);
                // A slow reply can arrive with the next request. Never cache it under that order's key.
                if(text.empty() || key.empty() || crypto::sha3_256(text) != key) {
                    Miss& entry = misses[key];
                    entry.retry = clock() + std::chrono::seconds(15) * (1 << std::min(entry.count, 8));
                    entry.count++;
                    continue;
                }
                misses.erase(key);
                value = values.emplace(key, std::move(text)).first;
            }
            found.emplace_back(key, value->second);
        }
        return found;
    }
private:
    struct Miss { int count = 0; Time retry; };
    Clock clock;
    std::map<std::string, std::string> values;
    std::map<std::string, Miss> misses;
};

}
#endif
