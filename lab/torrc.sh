#!/bin/bash
# windows branch on Linux: fake peers, and the torrc neroshopd writes is the same as main's
mkdir -p /home; [ -e /home/root ] || ln -s /root /home/root   # neroshopd uses /home/<user>
export DHT_VERSION=1.0 ROUNDS=3 HOME=/root
python3 -c 'import google.protobuf' 2>/dev/null || true
for v in main windows all; do echo "== peer.py $v"; rm -rf /root/.config/neroshop; unshare -n sh -c "ip link set lo up; timeout 900 python3 /tmp/lab/peer.py /tmp/bin/neroshopd-$v" > /tmp/peer-$v.txt 2>&1; echo "exit $?"; tail -12 /tmp/peer-$v.txt; done
for v in main windows; do rm -rf /root/.config/neroshop; unshare -n sh -c "ip link set lo up; timeout 30 /tmp/bin/neroshopd-$v --tor" > /tmp/torrc-$v.out 2>&1; cp /root/.config/neroshop/tor/torrc /tmp/torrc.$v; done
diff /tmp/torrc.main /tmp/torrc.windows && echo "TORRC IDENTICAL ($(wc -l < /tmp/torrc.main) lines)"
