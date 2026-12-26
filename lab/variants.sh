#!/bin/bash
# build every variant in one tree (incremental). ci lab files are in /tmp/lab, binaries go to /tmp/bin
set -o pipefail
J=$(nproc); NS=$PWD; mkdir -p /tmp/bin logs build
git config user.name ci; git config user.email ci@localhost
seed() { sed -i 's|{ "pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p",|{ getenv("LAB_SEED") ? getenv("LAB_SEED") : "pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p",|; s|#include <cstdint>|#include <cstdint>\n#include <cstdlib>|' src/neroshop_config.hpp; grep -q LAB_SEED src/neroshop_config.hpp; }
mk() { # NAME targets...
  local n=$1; shift
  (cd build && cmake .. -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=OFF > ../logs/cmake-$n.log 2>&1 && make -j$J "$@" > ../logs/make-$n.log 2>&1) || { echo "BUILD FAIL $n"; grep -n 'error' logs/make-$n.log | head -20; tail -20 logs/cmake-$n.log; return 1; }
  echo "BUILD PASS $n $(git log -1 --format=%h) $*"
  for t in "$@"; do cp "$(find build -name $t -type f -perm -u+x | head -1)" /tmp/bin/$t-$n; done
}
for v in "main origin/nf/y1-main neroshopd neroshop" "debounce origin/nf/y1-b-debounce neroshop" "replies origin/nf/y1-b-replies neroshopd neroshop" "keep origin/nf/y1-b-keep neroshopd" \
  "peers origin/nf/y1-b-peers neroshopd" "keepport origin/nf/y1-b-keepport neroshopd" "haveno origin/nf/y1-b-haveno neroshopd neroshop" "windows origin/nf/y1-b-windows neroshopd neroshop" \
  "chain origin/nf/y1-chain neroshopd neroshop" "chainpeers origin/nf/y1-chain-peers neroshopd" "all origin/nf/y1-all neroshopd neroshop"; do
  set -- $v; n=$1; r=$2; shift 2; git checkout -qf $r; seed; mk $n "$@"
done
git checkout -qf origin/nf/y1-main; ls -l /tmp/bin
