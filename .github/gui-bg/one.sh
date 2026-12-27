#!/bin/bash
# One daemon, one set of test data (made with the gui-base app), then measure the base or merged app.
# The daemon (no Qt) keeps its data in /home/<user>/.config/neroshop, so HOME must be that.
set -u
BINS=$1; O=$2; kind=$3; delay=$4; tag=$5; T=$(dirname "$(readlink -f "$0")")
export QT_QUICK_BACKEND=software NS_KIND=$kind NS_WORK=/tmp/work-$tag
rm -rf "$HOME/.config/neroshop" "$NS_WORK"; mkdir -p "$NS_WORK"
(cd $BINS/$kind && exec stdbuf -oL ./neroshopd) > $O/$tag-daemon.log 2>&1 & daemon=$!
for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
ss -ltn | grep -q ':50880' || { echo "$tag: daemon not listening"; tail -20 $O/$tag-daemon.log; exit 1; }
# keeps the daemon up between two runs of the GUI
python3 -c 'import socket,time; s=socket.create_connection(("127.0.0.1",50880)); time.sleep(900)' &
gui() {   # gui <build> <driver> <log> <seconds>
    (cd $BINS/$1 && NS_BENCH=$T/$2 timeout $4 xvfb-run -a stdbuf -oL ./neroshop) > $O/$tag-$3.log 2>&1
    echo "$tag $3 exit $?"
}
gui base setup.qml setup 200
[ $delay -gt 0 ] && sudo tc qdisc add dev lo root netem delay ${delay}ms
gui $kind measure.qml measure 400
gui $kind register.qml register 250
