#!/bin/bash
# Build neroshop and neroshopd for gui-base, each branch alone and the six merged, in one build tree.
set -u
G=$GITHUB_WORKSPACE; O=/tmp/gbg-out; B=/tmp/bins; mkdir -p $O $B
H=$(git -C $G rev-parse HEAD)
export PATH=/usr/lib/ccache:$PATH
mkdir -p $G/build
while read -r name sha; do
    n=${name#bg/}
    git -C $G checkout -qf "$sha" || exit 1
    cd $G/build
    if cmake .. -DCMAKE_BUILD_TYPE=Release -DNEROSHOP_BUILD_TESTS=OFF > $O/build-$n.log 2>&1 && make -j4 neroshopd neroshop >> $O/build-$n.log 2>&1; then
        echo "BUILD ok $n $sha"
        case $n in gui-base|merged)
            # the same two builds again with the test hook, for the measurements
            python3 /tmp/gbg/hook.py $G && make -j4 neroshop neroshopd >> $O/build-$n.log 2>&1 || { echo "BUILD hook failed $n"; grep -n 'error' $O/build-$n.log | head -30; }
            k=base; [ $n = merged ] && k=new
            mkdir -p $B/$k
            cp "$(find . -name neroshop -type f -perm -u+x | head -1)" "$(find . -name neroshopd -type f -perm -u+x | head -1)" $B/$k/
            git -C $G checkout -qf "$sha" ;;
        esac
    else
        echo "BUILD FAILED $n $sha"; grep -n 'error\|Error' $O/build-$n.log | head -40; tail -20 $O/build-$n.log
    fi
done < <(cat /tmp/gbg/base /tmp/gbg/branches; echo "merged $H") | tee $O/builds.txt
git -C $G checkout -qf $H
! grep -q 'FAILED\|hook failed' $O/builds.txt
