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
done < <(cat /tmp/gbg/base /tmp/gbg/branches; echo "merged $H") | tee $O/tests.txt
grep -c ^PASS $O/tests.txt; grep ^FAIL $O/tests.txt
! grep -q ^FAIL $O/tests.txt
