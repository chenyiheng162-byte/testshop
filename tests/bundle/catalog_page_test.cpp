// c++ -std=c++17 tests/catalog_page_test.cpp -o catalog_page_test
#include "../../src/gui/catalog_page.hpp"

#include <climits>
#include <iostream>

int main() {
    using neroshop::CatalogPage;
    constexpr int n = CatalogPage::pageSize;
    CatalogPage page;
    int failures = 0;
    auto check = [&](int total, int requested, int number, int count, int offset, int size) {
        page.update(total, requested);
        if(page.number != number || page.count() != count || page.offset() != offset || page.size() != size) {
            std::cerr << "FAIL  " << total << " results, requested page " << requested
                      << " -> page " << page.number << " of " << page.count()
                      << ", offset " << page.offset() << ", size " << page.size() << "\n";
            ++failures;
        }
    };

    check(0, 1, 0, 0, 0, 0);
    check(1, 0, 1, 1, 0, 1);
    check(n, 2, 1, 1, 0, n);
    check(n + 1, INT_MIN, 1, 2, 0, n);
    check(n + 1, INT_MAX, 2, 2, n, 1);
    check(2 * n, 2, 2, 2, n, n);
    check(2 * n + 1, page.number, 2, 3, n, n);
    check(2 * n + 1, 3, 3, 3, 2 * n, 1);
    check(2 * n, page.number, 2, 2, n, n);
    check(0, page.number, 0, 0, 0, 0);
    check(n + 2, page.number, 1, 2, 0, n);
    const int last = (INT_MAX - 1) / n;
    check(INT_MAX, INT_MAX, last + 1, last + 1, last * n, INT_MAX - last * n);

    if(failures == 0) std::cout << "ok    catalog pages\n";
    return failures != 0;
}
