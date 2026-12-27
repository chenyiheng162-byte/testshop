// Pipe the lab's generated records through the actual startup replay filter.
#include "order_republish.hpp"

#include <cassert>
#include <iostream>

struct Cache {
    std::string value;
    bool is_running() const { return true; }
    std::string get(const std::string&) const { return {}; }
    std::string get_cached(const std::string&) const { return value; }
};

int main() {
    Cache cache;
    int published = 0, rows = 0;
    std::string key;
    while (std::getline(std::cin, key, ' ') && std::getline(std::cin, cache.value)) {
        ++rows;
        neroshop::detail::OrderRepublish replay({key});
        replay.step(cache, [](const std::string&) { return false; },
            [&](const std::string& k, const std::string& value) {
                assert(k == key && value == cache.value);
                ++published;
            });
    }
    std::cout << published << "/" << rows << " eligible records\n";
    return rows > 0 && published == rows ? 0 : 1;
}
