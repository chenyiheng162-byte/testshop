#!/bin/bash
# peers: unit test, then tests/known_peers_test.py (real neroshopd, scripted SAM bridge) and late.py
mkdir -p /tmp/out /tmp/kp; git show origin/nf/y1-b-peers:tests/known_peers_test.py > /tmp/kp/known_peers_test.py
git checkout -qf origin/nf/y1-b-peers
cc -O1 -c external/sqlite/sqlite3.c -o /tmp/sqlite3.o
for s in address,undefined thread; do g++ -std=c++17 -pthread -DFMT_HEADER_ONLY -fsanitize=$s -Iexternal/sqlite -Iexternal/json/single_include -Iexternal/fmt/include tests/peer_store_test.cpp src/core/database/sqlite3/sqlite3.cpp /tmp/sqlite3.o -ldl -o /tmp/t && { echo "== peer_store_test $s"; ASAN_OPTIONS=detect_leaks=0 setarch -R /tmp/t | tail -2; }; done
git checkout -qf origin/nf/y1-main
run() { (cd /tmp; timeout 600 unshare -mn sh -c "ip link set lo up; mount -t tmpfs tmpfs /home; $1") > /tmp/out/$2.txt 2>&1; echo "== $2 exit $?"; grep -E '^(ok|FAIL)|passed|Error' /tmp/out/$2.txt | tail -14; }
export ASAN_OPTIONS=detect_leaks=0
for v in "main 3" "peers 10" "chain 3" "chainpeers 10" "all 3"; do set -- $v
  for i in $(seq $2); do run "python3 /tmp/kp/known_peers_test.py /tmp/bin/neroshopd-$1" $1-$i; done
done
for i in 1 2 3; do run "python3 /tmp/lab/late.py /tmp/kp/known_peers_test.py /tmp/bin/neroshopd-chainpeers" late-$i; done
echo "== SUMMARY"; for f in /tmp/out/*.txt; do echo "$(basename $f .txt): $(grep -E 'passed' $f | tail -1)"; done
