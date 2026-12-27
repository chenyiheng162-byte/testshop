#!/bin/bash
# One daemon and the five GUI runs, in a private network and process namespace. usage: walk.sh <bin dir> <out dir>
set -u
BIN=$1; O=$2; T=$(dirname "$(readlink -f "$0")")
export QT_QUICK_BACKEND=software NS_WORK=/tmp/walk-$(basename $O) NS_SHOTS=$O NS_BENCH=$T/walk.qml
rm -rf "$HOME/.config/neroshop" "$NS_WORK"; mkdir -p "$NS_WORK" "$O"
(cd $BIN && NS_IPC_PORT=50882 exec stdbuf -oL ./neroshopd) > $O/daemon.log 2>&1 &
for i in $(seq 90); do ss -ltn | grep -q ':50882' && break; sleep 1; done
ss -ltn | grep -q ':50882' || { echo "daemon not listening"; tail -20 $O/daemon.log; exit 1; }
python3 $T/relay.py 50880 50882 &
for i in $(seq 20); do ss -ltn | grep -q ':50880' && break; sleep 1; done
for run in seed shop reload checkout stale newdevice register; do
    (cd $BIN && NS_RUN=$run NS_FAULT=$NS_WORK/fault NS_PUTS=$NS_WORK/puts timeout 240 xvfb-run -a -s "-screen 0 1600x1200x24" stdbuf -oL ./neroshop) > $O/$run.log 2>&1
    rc=$?
    echo "== $run exit $rc"
    grep -a '^BENCH' $O/$run.log
    [ $rc = 0 ] || { echo "-- last lines"; tail -15 $O/$run.log; }
    grep -a "TypeError\|ReferenceError\|Binding loop" $O/$run.log | grep -ai "cart\|checkout\|product" | head -5
done
