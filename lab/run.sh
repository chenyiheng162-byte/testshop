#!/bin/bash
# run.sh NAME  (root, no network except lo): run build/<gui> with the rig N times
cd /tmp/gui-$1; ip link set lo up; export HOME=/root QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software XDG_RUNTIME_DIR=/tmp
for i in $(seq ${N:-3}); do
  python3 $LAB/mkdb.py; : > /tmp/fake.log; rm -rf /root/.config/neroshop/tor
  timeout -k 5 400 ./neroshop > out-$i.txt 2>&1; echo "exit $?"; cp /tmp/fake.log fake-$i.txt
  echo "== $1 run $i"; grep RIG out-$i.txt; echo "requests: $(grep -vc status fake-$i.txt) (shoes $(grep -c shoes fake-$i.txt), boots $(grep -c boots fake-$i.txt), removes $(grep -c '^[0-9.]* remove' fake-$i.txt))"
  sleep 75
done
grep -v RIG out-1.txt | tail -${T:-15}
