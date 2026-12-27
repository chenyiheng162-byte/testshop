#pragma once

// Shared helper for IPC "get" calls from the app. A failed lookup only means the value is
// unavailable right now, never that the key should be removed from local storage or mappings.
// Callers that scan mappings can opt into short exponential backoff so dead keys do not repeat
// network timeouts on every page open.

#include "client.hpp"
#include "../rpc/protobuf.hpp"
#include "../../tools/logger.hpp"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

namespace neroshop {

namespace detail {

struct MissedKeyEntry {
    int misses = 0;
    bool defer = false;
    std::chrono::steady_clock::time_point retry_at{};
};

inline constexpr size_t GET_VALUE_BACKOFF_MAX_ENTRIES = 5000;
inline constexpr std::chrono::seconds GET_VALUE_BACKOFF_BASE{30};
inline constexpr std::chrono::seconds GET_VALUE_BACKOFF_MAX{300};

inline std::mutex& missed_keys_mutex() {
    static std::mutex m;
    return m;
}

inline std::unordered_map<std::string, MissedKeyEntry>& missed_keys_map() {
    static std::unordered_map<std::string, MissedKeyEntry> m;
    return m;
}

inline bool parse_get_reply(const std::vector<uint8_t>& response, std::string& value, bool& got_error) {
    got_error = false;
    if (response.empty()) return false;
#if defined(NEROSHOP_USE_PROTOBUF)
    neroshop::DhtMessage resp_msg;
    if (!resp_msg.ParseFromArray(response.data(), static_cast<int>(response.size()))) {
        return false;
    }
    if (resp_msg.has_error()) {
        log_trace("Received error (get): {}", resp_msg.error().DebugString());
        got_error = true;
        return false;
    }
    if (resp_msg.has_response()) {
        log_trace("Received response (get): {}", resp_msg.response().DebugString());
        const auto& data_map = resp_msg.response().response().data();
        auto it = data_map.find("value");
        if (it != data_map.end()) {
            value = it->second;
            return true;
        }
    }
#endif
    return false;
}

} // namespace detail

inline void reset_get_value_backoff() {
    std::scoped_lock lock(detail::missed_keys_mutex());
    detail::missed_keys_map().clear();
}

// Each synchronous list gets its own connection. A late answer must not
// hold up the main client or force every later row to wait for it again.
struct DhtScan {
    bool get(const std::string& key, std::string& value);
    static constexpr std::chrono::seconds budget{5};
    std::unique_ptr<Client> client;
    std::chrono::steady_clock::duration failed_wait{};
    std::vector<std::string> missed;
    bool local_only = false;
    bool stopped = false;
};

// Fetches the DHT value for `key` without deleting local records on failure.
// When `use_backoff` is true, repeated misses back off (first error reply allows one immediate retry,
// then 30s, 60s, 120s, 240s, capped at 300s) and only check the daemon's local cache during
// the cooldown.
inline bool get_dht_value(Client& client,
                          const std::string& key,
                          std::string& value,
                          bool use_backoff = false,
                          std::chrono::steady_clock::time_point now = std::chrono::steady_clock::now(),
                          DhtScan* scan = nullptr) {
    value.clear();
    bool in_cooldown = scan && scan->local_only;
    if (use_backoff) {
        std::scoped_lock lock(detail::missed_keys_mutex());
        auto& map = detail::missed_keys_map();
        auto it = map.find(key);
        if (it != map.end() && !in_cooldown) {
            in_cooldown = now < it->second.retry_at || (scan && it->second.defer);
            if (scan) it->second.defer = false;
        }
    }

    std::vector<uint8_t> response;
    if (in_cooldown) {
        client.get_local(key, response);
    } else {
        client.get(key, response);
    }

    bool got_error = false;
    if (detail::parse_get_reply(response, value, got_error)) {
        std::scoped_lock lock(detail::missed_keys_mutex());
        detail::missed_keys_map().erase(key);
        return true;
    }

    if (scan) {
        scan->failed_wait += std::chrono::steady_clock::now() - now;
        if (response.empty()) {
            // Do not send the next request behind an unanswered one.
            scan->failed_wait = DhtScan::budget;
        }
    }
    if (use_backoff && !in_cooldown) {
        std::scoped_lock lock(detail::missed_keys_mutex());
        auto& map = detail::missed_keys_map();
        if (map.size() >= detail::GET_VALUE_BACKOFF_MAX_ENTRIES && map.find(key) == map.end()) {
            map.erase(map.begin());
        }
        auto& entry = map[key];
        entry.misses = std::min(entry.misses + 1, 6);
        if (entry.misses == 1 && got_error) {
            // Grant one immediate retry so a brief peer hiccup recovers right away.
            entry.retry_at = now;
        } else {
            const int shift = std::max(entry.misses - 2, 0);
            const auto delay = std::min(detail::GET_VALUE_BACKOFF_BASE * (1 << shift), detail::GET_VALUE_BACKOFF_MAX);
            entry.retry_at = now + delay;
        }
    }
    return false;
}

inline bool DhtScan::get(const std::string& key, std::string& value) {
    using Clock = std::chrono::steady_clock;
    value.clear();
    if (stopped) return false;
    if (failed_wait >= budget) {
        if (local_only) {
            stopped = true;
            return false;
        }
        // Give later rows a turn on the next visit, even if the first
        // misses have already reached their retry time by then.
        client.reset();
        std::scoped_lock lock(detail::missed_keys_mutex());
        auto& map = detail::missed_keys_map();
        for (const auto& old : missed) {
            auto it = map.find(old);
            if (it != map.end()) it->second.defer = true;
        }
        local_only = true;
        failed_wait = {};
    }
    if (!client) {
        client = std::make_unique<Client>();
        if (!client->connect(NEROSHOP_IPC_DEFAULT_PORT, NEROSHOP_LOOPBACK_ADDRESS)) {
            stopped = true;
            return false;
        }
    }
    if (get_dht_value(*client, key, value, true, Clock::now(), this)) return true;
    if (!local_only && missed.size() < detail::GET_VALUE_BACKOFF_MAX_ENTRIES) missed.push_back(key);
    return false;
}

} // namespace neroshop
