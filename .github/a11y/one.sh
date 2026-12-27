#!/bin/bash
# Own network and process namespace: daemon, test data, then the GUI under Xvfb with a session bus.
set -u
BINS=$1; O=$2; kind=$3; T=$(dirname "$(readlink -f "$0")")
export PAGES="$(cat $T/pages 2>/dev/null)"
export QT_QUICK_BACKEND=software NS_KIND=base NS_WORK=/tmp/work-$kind LANG=C.UTF-8 LC_ALL=C.UTF-8
rm -rf "$HOME/.config/neroshop" "$NS_WORK"; mkdir -p "$NS_WORK" "$O/$kind"
$BINS/monerod --regtest --offline --fixed-difficulty 1 --no-igd --non-interactive --data-dir /tmp/monerod-$kind --p2p-bind-port 18080 --rpc-bind-ip 127.0.0.1 --rpc-bind-port 18081 > $O/$kind/monerod.log 2>&1 &
(cd $BINS/daemon && exec stdbuf -oL ./neroshopd) > $O/$kind/daemon.log 2>&1 &
for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
python3 -c 'import socket,time; s=socket.create_connection(("127.0.0.1",50880)); time.sleep(3000)' &
(cd $BINS/$kind && NS_BENCH=$T/setup.qml timeout 400 xvfb-run -a stdbuf -oL ./neroshop) > $O/$kind/setup.log 2>&1
grep -a '^BENCH' $O/$kind/setup.log
[ -s $NS_WORK/data.json ] || { echo 'no test data'; grep -av '^recv:' $O/$kind/setup.log | tail -20; exit 1; }
export NS_KIND=$kind
timeout -k 20 3900 xvfb-run -a -s "-screen 0 1280x2400x24" dbus-run-session -- python3 -u $T/a11y.py $BINS/$kind $T $O/$kind $kind 2>&1 | tee $O/$kind/drive.log
