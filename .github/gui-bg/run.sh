#!/bin/bash
# Inside a network namespace with loopback only (nothing leaves the machine): real neroshopd, real GUI.
# usage: sudo unshare -n bash run.sh <dir with base/ and new/ builds> <out dir>
set -u
BINS=$1; O=$2; T=/tmp/gbg
ip link set lo up
export HOME=/root QT_QUICK_BACKEND=software
tor_off() { pkill -P "$1" 2>/dev/null; }
for delay in 0 100; do
  for rep in 1 2 3; do
    for kind in base new; do
      tag=$kind-delay$delay-r$rep
      rm -rf /root/.config/neroshop /root/.config/Unknown* /tmp/work; mkdir -p /tmp/work
      export NS_KIND=$kind NS_WORK=/tmp/work
      (cd $BINS/$kind && exec ./neroshopd) > $O/$tag-daemon.log 2>&1 & daemon=$!
      for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
      ss -ltn | grep -q ':50880' || { echo "$tag: daemon not listening"; tail -20 $O/$tag-daemon.log; kill $daemon; continue; }
      # keeps the daemon up between two runs of the GUI
      python3 -c 'import socket,time; s=socket.create_connection(("127.0.0.1",50880)); time.sleep(900)' & hold=$!
      (cd $BINS/base && NS_BENCH=$T/setup.qml timeout 300 xvfb-run -a ./neroshop) > $O/$tag-setup.log 2>&1
      [ $delay -gt 0 ] && tc qdisc add dev lo root netem delay ${delay}ms
      (cd $BINS/$kind && NS_BENCH=$T/measure.qml timeout 400 xvfb-run -a ./neroshop) > $O/$tag-measure.log 2>&1
      echo "$tag measure exit $?"
      (cd $BINS/$kind && NS_BENCH=$T/register.qml timeout 300 xvfb-run -a ./neroshop) > $O/$tag-register.log 2>&1
      echo "$tag register exit $?"
      [ $delay -gt 0 ] && tc qdisc del dev lo root
      kill $hold $daemon 2>/dev/null; tor_off $daemon; wait $daemon 2>/dev/null
      grep -h '^BENCH' $O/$tag-*.log | sed "s/^/$tag /"
    done
  done
done
