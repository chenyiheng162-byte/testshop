#!/bin/bash
# The whole GUI and daemon for each branch, in one build tree. One binary dir per branch.
set -u
G=$GITHUB_WORKSPACE; O=/tmp/k8out; B=/tmp/bins; mkdir -p $O $B
export PATH=/usr/lib/ccache:$PATH
fail=0
while read -r n sha; do
    git -C $G checkout -qf "$sha" || exit 1
    python3 /tmp/k8/hook.py $G || exit 1
    rm -rf $G/build/CMakeCache.txt; mkdir -p $G/build; cd $G/build
    if cmake .. -DCMAKE_BUILD_TYPE=Release -DNEROSHOP_BUILD_TESTS=OFF > $O/build-$n.log 2>&1 && make -j4 neroshopd neroshop >> $O/build-$n.log 2>&1; then
        echo "BUILD ok $n $sha"; mkdir -p $B/$n
        cp "$(find . -name neroshop -type f -perm -u+x | head -1)" "$(find . -name neroshopd -type f -perm -u+x | head -1)" $B/$n/
    else
        echo "BUILD FAILED $n $sha"; grep -nE 'error|Error' $O/build-$n.log | head -40; tail -20 $O/build-$n.log; fail=1
    fi
    git -C $G checkout -qf "$sha"
done < /tmp/k8/branches
M=$(find $G/external/monero-cpp/external/monero-project/build -name monerod -type f | head -1)
[ -n "$M" ] && cp "$M" $B/monerod || { echo "no monerod in the build"; fail=1; }
exit $fail
