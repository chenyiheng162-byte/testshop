#!/bin/bash
# One daemon and one GUI in a private network namespace (only lo). usage: walk.sh <bin dir> <out dir>
set -u
BIN=$1; O=$2; T=$(dirname "$(readlink -f "$0")")
export QT_QUICK_BACKEND=software NS_WORK=/tmp/walk-$(basename $O) NS_SHOTS=$O NS_BENCH=$T/search.qml NS_FAULT=/tmp/none
rm -rf "$HOME/.config/neroshop" "$NS_WORK"; mkdir -p "$NS_WORK" "$O"
(cd $BIN && exec stdbuf -oL ./neroshopd) > $O/daemon.log 2>&1 &
for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
ss -ltn | grep -q ':50880' || { echo "daemon not listening"; tail -20 $O/daemon.log; exit 1; }
(cd $BIN && timeout 240 xvfb-run -a -s "-screen 0 1600x1200x24" stdbuf -oL ./neroshop) > $O/gui.log 2>&1
echo "exit $?"; grep -a '^BENCH' $O/gui.log; grep -a "sqlite3_\|fts5" $O/gui.log | head
grep -aq '^BENCH end' $O/gui.log || { tail -20 $O/gui.log; exit 1; }
