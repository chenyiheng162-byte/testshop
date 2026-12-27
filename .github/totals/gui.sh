#!/bin/bash
# usage: gui.sh <binary dir> <label> <out dir>   (run inside a private network namespace)
set -u
BIN=$1; L=$2; O=$3; T=$(dirname "$(readlink -f "$0")")
rm -rf "$HOME/.config/neroshop" /tmp/work; mkdir -p /tmp/work
export DISPLAY=:99 QT_QUICK_BACKEND=software NS_WORK=/tmp/work
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99   # left over from the previous run
Xvfb :99 -screen 0 1600x1000x24 >/dev/null 2>&1 & xvfb=$!
(cd $BIN && exec stdbuf -oL ./neroshopd) > $O/$L-daemon.log 2>&1 & daemon=$!
for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
(cd $BIN && NS_BENCH=$T/cart.qml exec stdbuf -oL ./neroshop) > $O/$L-gui.log 2>&1 & gui=$!
wait_for() { for i in $(seq 120); do grep -aq "$1" $O/$L-gui.log && return 0; sleep 1; done; echo "$L: timed out waiting for $1"; return 1; }
click() { read -r x y < <(grep -a "^BENCH button $1 " $O/$L-gui.log | head -1 | awk '{print $(NF-1), $NF}'); xdotool mousemove $x $y click 1; }
rc=0
if wait_for '^BENCH button checkout '; then
    sleep 3; import -window root $O/$L-cart.png; click checkout
    if wait_for '^BENCH button Place order '; then
        sleep 3; import -window root $O/$L-checkout.png; click 'Place order'
        wait_for '^BENCH ordered' || rc=1
        sleep 3; import -window root $O/$L-after.png
    else rc=1; fi
else rc=1; import -window root $O/$L-failed.png; fi
kill $gui $daemon 2>/dev/null; sleep 2; kill $xvfb 2>/dev/null; wait $xvfb 2>/dev/null
grep -a -E '^BENCH|^value: |^Subtotal:|^Order total:' $O/$L-gui.log
exit $rc
