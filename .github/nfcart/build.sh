#!/bin/bash
# usage: build.sh <name> <commit>: build that tree with the test hooks into /tmp/bins/<name>
set -eu
export PATH=/usr/lib/ccache:$PATH
cd $GITHUB_WORKSPACE
git checkout -qf $2
python3 /tmp/nfcart/hook.py . && python3 /tmp/nfcart/hook2.py .
mkdir -p build /tmp/bins/$1 /tmp/nfcart-out; cd build
{ cmake .. -DCMAKE_BUILD_TYPE=Release -DNEROSHOP_BUILD_TESTS=OFF && make -j4 neroshopd neroshop; } > /tmp/nfcart-out/build-$1.log 2>&1 || {
    grep -n 'error' /tmp/nfcart-out/build-$1.log | head -30; tail -20 /tmp/nfcart-out/build-$1.log; exit 1; }
cp "$(find . -name neroshop -type f -perm -u+x | head -1)" "$(find . -name neroshopd -type f -perm -u+x | head -1)" /tmp/bins/$1/
echo "built $1 $2"
git -C .. checkout -qf $2
