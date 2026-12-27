#!/bin/bash
# Run every market test of the base, of each branch on its own, and of the six branches merged.
set -u
G=$GITHUB_WORKSPACE; O=/tmp/gbg-out; mkdir -p $O/tests; H=$(git -C $G rev-parse HEAD)
cp -r $G/.github/gui-bg /tmp/gbg
fail=0
while read -r name sha; do
    n=${name#bg/}
    git -C $G checkout -qf "$sha" || exit 1
    cd $G
    shopt -s nullglob
    scripts=(tests/market/*.sh)
    for t in "${scripts[@]}" tests/market/*.cjs tests/market/*.py; do
        b=$(basename "$t")
        case $b in
            qt_test.sh) continue ;;
            *.cjs|*.py) grep -qF "$b" "${scripts[@]}" /dev/null && continue ;;
        esac
        case $b in *.sh) run=sh ;; *.cjs) run=node ;; *) run=python3 ;; esac
        log=$O/tests/$n-$b.log
        if timeout 600 $run "$t" > "$log" 2>&1; then echo "PASS $n $b"; else
            echo "FAIL $n $b (exit $?)"; fail=1; tail -40 "$log"; fi
    done
    for c in write_receipt loader_submit inventory_edit seller_rating; do
        [ -f tests/market/$c.cpp ] || continue
        extra=; [ $c = loader_submit ] && extra=src/gui/value_loader.cpp
        log=$O/tests/$n-$c.log
        if (c++ -std=c++17 -pthread -include netinet/in.h -DFMT_HEADER_ONLY -Isrc -isystem external/json/single_include -isystem external/fmt/include \
            tests/market/$c.cpp $extra -lsqlite3 -o /tmp/$n-$c && timeout 300 /tmp/$n-$c) > $log 2>&1; then echo "PASS $n $c"; else
            echo "FAIL $n $c"; tail -40 $log; fi
    done
done < <(cat /tmp/gbg/base /tmp/gbg/branches; echo "merged $H") | tee $O/tests.txt
grep -c ^PASS $O/tests.txt; grep ^FAIL $O/tests.txt
! grep -q ^FAIL $O/tests.txt
