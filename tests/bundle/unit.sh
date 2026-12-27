#!/bin/bash
# Offline tests without the whole program
fail=0
run() { local n=$1; shift; if "$@" > /tmp/$n.log 2>&1; then echo "PASS $n"; else echo "FAIL $n"; tail -40 /tmp/$n.log; fail=1; fi; }
bins=$(pkg-config --variable=host_bins Qt5Core); git submodule update -q --init --depth 1 external/json external/fmt external/stduuid 2>/dev/null
page() { g++ -std=c++17 -Wall -Wextra -Werror tests/bundle/catalog_page_test.cpp -o /tmp/p1 && /tmp/p1; }
model() { $bins/moc src/gui/catalog_page_model.hpp -o /tmp/moc_p.cpp && g++ -std=c++17 -fPIC -Isrc/gui tests/bundle/catalog_page_model_test.cpp /tmp/moc_p.cpp $(pkg-config --cflags --libs Qt5Core) -o /tmp/p2 && /tmp/p2; }
search() { head -20 tests/search_query_test.cpp | grep -i 'c++\|g++'; g++ -std=c++17 -fPIC -Isrc tests/search_query_test.cpp $(pkg-config --cflags --libs Qt5Core sqlite3) -o /tmp/p3 && /tmp/p3; }
without() { # the same test has to fail without the two connections that drop rows at once
    mkdir -p /tmp/before/src/gui /tmp/before/tests/bundle; cp src/gui/catalog_page.hpp /tmp/before/src/gui/; cp tests/bundle/catalog_page_model_test.cpp /tmp/before/tests/bundle/
    sed '/&CatalogPageModel::drop/d' src/gui/catalog_page_model.hpp > /tmp/before/src/gui/catalog_page_model.hpp
    cd /tmp/before && $bins/moc src/gui/catalog_page_model.hpp -o moc.cpp && g++ -std=c++17 -fPIC -Isrc/gui tests/bundle/catalog_page_model_test.cpp moc.cpp $(pkg-config --cflags --libs Qt5Core) -o t || return 1
    ./t > out; grep FAIL out; [ $(grep -c 'FAIL.*no empty row' out) = 2 ]; }
run catalog_page page; (run fails_without_the_fix without; exit $fail) || fail=1; grep FAIL /tmp/fails_without_the_fix.log; run catalog_page_model model; run search_query search
stock_before() { # the same test on the cart before the fix: these seven have to fail
    mkdir -p /tmp/unfixed && git archive f2f59612 src proto | tar x -C /tmp/unfixed; sh tests/market/cart_stock.sh /tmp/unfixed > /tmp/unfixed.out 2>&1; grep -E '^(ok|FAIL) ' /tmp/unfixed.out || { tail -30 /tmp/unfixed.out; return 1; }
    [ $(grep -c '^ok ' /tmp/unfixed.out) = 3 ] && grep -q '^FAIL  answer after 6 s:' /tmp/unfixed.out && grep -q 'gone from the search index' /tmp/unfixed.out; }
run cart_stock sh tests/market/cart_stock.sh; grep -E '^(ok|FAIL) ' /tmp/cart_stock.log; run cart_stock_before stock_before; cat /tmp/cart_stock_before.log
for t in tests/market/fresh_values.sh tests/market/seller_profile.sh tests/market/seller_qt.sh; do run $(basename $t .sh) sh $t; done
for t in loader_reconnect status_poll sync_bar local_node; do run $t python3 tests/$t.py; done
for t in catalog_sort empty_category cart_feedback seller_rating stock_enter confirm_delist; do run $t node tests/market/$t.cjs; done
BASE=$(git merge-base HEAD origin/main 2>/dev/null || echo HEAD~20)
changed="CatalogGrid PaginationBar ProductDialog CartPage CatalogPage HomePage ProductPage ProfilePage CatalogList SettingsDialog MainPage main InventoryTable StorePage"
for q in $changed; do run "qmllint-$q" $bins/qmllint $(git ls-files "qml/*/$q.qml" "qml/$q.qml" "qml/pages/subpages/$q.qml"); done
exit $fail
