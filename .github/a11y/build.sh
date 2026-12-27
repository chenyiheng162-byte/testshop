#!/bin/bash
# neroshop + neroshopd (with the test hook) for main ("base") and for this commit ("new").
set -u
G=$GITHUB_WORKSPACE; O=/tmp/a11y-out; B=/tmp/bins; mkdir -p $O $B $G/build
export PATH=/usr/lib/ccache:$PATH
H=$(git -C $G rev-parse HEAD)
cp "$(find $G/external/monero-cpp/external/monero-project/build -name monerod -type f -perm -u+x | head -1)" $B/monerod || exit 1
for spec in base:4db5a3a2c867e201ea3623330c7338436a03e3cd new:$H; do
    k=${spec%%:*}; sha=${spec#*:}
    git -C $G checkout -qf $sha || exit 1
    python3 /tmp/a11y/hook.py $G || exit 1
    cd $G/build
    cmake .. -DCMAKE_BUILD_TYPE=Release -DNEROSHOP_BUILD_TESTS=OFF > $O/build-$k.log 2>&1 && T="neroshopd neroshop" && { make -j4 $T >> $O/build-$k.log 2>&1 || make $T >> $O/build-$k.log 2>&1; } \
        || { grep -n 'error\|Error' $O/build-$k.log | head -40; tail -20 $O/build-$k.log; exit 1; }
    mkdir -p $B/$k
    cp "$(find . -name neroshop -type f -perm -u+x | head -1)" "$(find . -name neroshopd -type f -perm -u+x | head -1)" $B/$k/
    echo "BUILD ok $k $(git -C $G rev-parse HEAD)" | tee -a $O/builds.txt
    git -C $G checkout -qf $H
done
