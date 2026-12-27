#!/bin/bash
# stock and rating changes on one build. usage: walkset.sh <bin> <out>
set -u
B=$1; O=$2; T=$(dirname "$(readlink -f "$0")")
export QT_QUICK_BACKEND=software NS_WORK=/tmp/walk-set NS_SHOTS=$O NS_BENCH=$T/walk.qml
rm -rf "$HOME/.config/neroshop" "$NS_WORK"; mkdir -p "$NS_WORK" "$O"
(cd $B && NS_IPC_PORT=50882 exec stdbuf -oL ./neroshopd) > $O/daemon.log 2>&1 &
for i in $(seq 90); do ss -ltn | grep -q ':50882' && break; sleep 1; done
python3 $T/relay.py 50880 50882 & for i in $(seq 20); do ss -ltn | grep -q ':50880' && break; sleep 1; done
(cd $B && NS_RUN=set-check NS_FAULT=$NS_WORK/fault timeout 300 xvfb-run -a -s "-screen 0 1600x1200x24" stdbuf -oL ./neroshop) > $O/set.log 2>&1; rc=$?
echo "== set-check exit $rc"; grep -a '^BENCH SET' $O/set.log; [ $rc = 0 ] || tail -15 $O/set.log
