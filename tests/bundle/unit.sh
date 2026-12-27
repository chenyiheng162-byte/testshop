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
for t in tests/market/fresh_values.sh tests/market/seller_profile.sh tests/market/seller_qt.sh; do run $(basename $t .sh) sh $t; done
for t in loader_reconnect status_poll; do run $t python3 tests/$t.py; done
for t in catalog_sort empty_category; do run $t node tests/market/$t.cjs; done
BASE=$(git merge-base HEAD origin/main 2>/dev/null || echo HEAD~20)
changed="CatalogGrid PaginationBar CatalogPage HomePage ProductPage ProfilePage CatalogList main"
for q in $changed; do run "qmllint-$q" $bins/qmllint $(git ls-files "qml/*/$q.qml" "qml/$q.qml" "qml/pages/subpages/$q.qml"); done
exit $fail
