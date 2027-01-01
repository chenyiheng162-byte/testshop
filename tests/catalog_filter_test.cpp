// Standalone C++17 test, no daemon, wallet or Qt required.
#include "../src/gui/catalog_filter.hpp"
#include "../src/gui/catalog_page.hpp"

#include <limits>
#include <stdexcept>
#include <vector>

using namespace neroshop;
using namespace neroshop::catalog;

#define CHECK(expr) do { if(!(expr)) throw std::runtime_error(#expr); } while(false)

int main() {
    CHECK(matchesCondition("Used - Good", "Used"));
    CHECK(!matchesCondition("Unused", "Used"));
    CHECK(matchesCondition("Renewed", "Refurbished/Renewed"));
    CHECK(!matchesCondition("", "New"));
    CHECK(!matchesRating(4, 0, 0));
    CHECK(!matchesRating(4, 11, 3));
    CHECK(matchesRating(4, 12, 3));

    CHECK(matchesPrice(0, 0, 0, 0, 0));
    CHECK(matchesPrice(45, 180, 200, 50, 50));
    CHECK(!matchesPrice(45, 180, 200, -1, 49));
    CHECK(!matchesPrice(45, 180, 200, 51, -1));
    CHECK(!matchesPrice(45, 0, 200, 0, 100));
    CHECK(!matchesPrice(45, 180, 0, 0, 100));
    for(double bad : {-1., 1e300, std::numeric_limits<double>::infinity(),
                      std::numeric_limits<double>::quiet_NaN()})
        CHECK(!matchesPrice(bad, 1, 1, -1, -1));

    // The cheapest matching entry starts beyond the first unfiltered page.
    std::vector<int> results;
    for(int i = 30; i >= 0; --i) {
        if(matchesPrice(i, 1, 1, 0, 24)) results.push_back(i);
    }
    for(bool ascending : {true, false}) {
        const std::string_view quoted, missing = "CHF";
        CHECK(priceBefore(quoted, 1, 2, missing, 0.1, 0, ascending));
        CHECK(priceBefore(quoted, 1, 2, quoted, 1, 3, ascending));
        std::sort(results.begin(), results.end(), [&](int a, int b) {
            return priceBefore(quoted, a, 0, quoted, b, 0, ascending);
        });
        CatalogPage page;
        page.update(static_cast<int>(results.size()), 2);
        CHECK(page.total == 25 && page.count() == 2 && page.size() == 1);
        CHECK(page.offset() == 24 && results.at(page.offset()) == (ascending ? 24 : 0));
        page.update(24, page.number);
        CHECK(page.number == 1 && page.size() == 24 && page.offset() == 0);
        page.update(0, page.number);
        CHECK(page.number == 0 && page.count() == 0 && page.size() == 0);
    }
}
