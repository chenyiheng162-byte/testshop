#!/bin/bash
# base (main), old (first background login), new (this change), merged (all six): plain build, then the same with the timing hook
set -u
G=$GITHUB_WORKSPACE; O=/tmp/gbg-out; mkdir -p $O /tmp/bins /tmp/bins2; H=$(git -C $G rev-parse HEAD)
export PATH=/usr/lib/ccache:$PATH; mkdir -p $G/build
find_bins() { cp "$(find . -name neroshop -type f -perm -u+x | head -1)" "$(find . -name neroshopd -type f -perm -u+x | head -1)" "$1/"; }
while read -r k sha; do
    git -C $G checkout -qf "$sha" || exit 1; cd $G/build
    if cmake .. -DCMAKE_BUILD_TYPE=Release -DNEROSHOP_BUILD_TESTS=OFF -DOPENSSL_USE_STATIC_LIBS=OFF > $O/build-$k.log 2>&1 && make -j4 neroshopd neroshop >> $O/build-$k.log 2>&1; then echo "BUILD ok $k $sha"; else
        echo "BUILD FAILED $k"; grep -n 'error\|Error' $O/build-$k.log | head -40; tail -20 $O/build-$k.log; continue; fi
    python3 /tmp/gbg/login-hook.py $G && make -j4 neroshop neroshopd >> $O/build-$k.log 2>&1 || { echo "BUILD hook failed $k"; grep -n 'error' $O/build-$k.log | head -30; }
    case $k in merged) d=/tmp/bins2/new ;; *) d=/tmp/bins/$k ;; esac
    mkdir -p $d; find_bins $d; [ $k = base ] && { mkdir -p /tmp/bins2/base; find_bins /tmp/bins2/base; }
    git -C $G checkout -qf "$sha"
done < <(echo "base $(cut -d' ' -f2 /tmp/gbg/base)"; echo "old $(sed -n 1p /tmp/gbg/branches | cut -d' ' -f2)"; echo "new $(sed -n 2p /tmp/gbg/branches | cut -d' ' -f2)"; echo "merged $H") | tee $O/builds.txt
git -C $G checkout -qf $H
! grep -q 'FAILED\|hook failed' $O/builds.txt
