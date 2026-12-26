#!/bin/bash
# neroshop + neroshopd (with the test hook) for main ("base") and for this commit ("new").
set -u
G=$GITHUB_WORKSPACE; O=/tmp/a11y-out; B=/tmp/bins; mkdir -p $O $B $G/build
export PATH=/usr/lib/ccache:$PATH
H=$(git -C $G rev-parse HEAD)
for spec in base:5ea9b01b34319ccf08356b6710b59c91bff4dd96 new:$H; do
    k=${spec%%:*}; sha=${spec#*:}
    git -C $G checkout -qf $sha && python3 /tmp/a11y/hook.py $G || exit 1
    cd $G/build
    cmake .. -DCMAKE_BUILD_TYPE=Release -DNEROSHOP_BUILD_TESTS=OFF > $O/build-$k.log 2>&1 && make -j4 neroshopd neroshop >> $O/build-$k.log 2>&1 \
        || { grep -n 'error\|Error' $O/build-$k.log | head -40; tail -20 $O/build-$k.log; exit 1; }
    mkdir -p $B/$k
    cp "$(find . -name neroshop -type f -perm -u+x | head -1)" "$(find . -name neroshopd -type f -perm -u+x | head -1)" $B/$k/
    echo "BUILD ok $k $(git -C $G rev-parse HEAD)" | tee -a $O/builds.txt
    git -C $G checkout -qf $H
done
