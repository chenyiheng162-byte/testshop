#!/bin/bash
# run.sh NAME APPDIR : the real neroshop window and real Tor. neroshopd is a stand-in that only sleeps, so nothing joins the neroshop network.
# User "gui" may only use loopback, except the process group "tornet" that Tor runs in.
name=$1 app=$2 out=$PWD/out/$1; mkdir -p $out; fail=0
H=/home/gui; C=$H/.config/neroshop
as(){ sudo -u gui -g "$1" env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_CACHE_HOME HOME=$H USER=gui LOGNAME=gui XDG_RUNTIME_DIR=$H/run LD_LIBRARY_PATH=$app DISPLAY=:77 QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 "${@:2}"; }
cleanup(){ sudo pkill -u gui; sleep 2; sudo pkill -9 -u gui; sleep 1; }
fresh(){ cleanup; sudo rm -rf $H/.config $H/.cache; as gui mkdir -p $C/tor/data; as gui mkdir -p -m 700 $H/run; printf '%s\n' "DataDirectory $C/tor/data" "SocksPort 127.0.0.1:9052" "ControlPort 127.0.0.1:9053" "CookieAuthentication 1" "Log notice stdout" "Log notice file $C/tor/data/tor.log" | as gui tee $C/tor/torrc >/dev/null; }
tor(){ as tornet tor -f $C/tor/torrc > $out/$1.tor.txt 2>&1 & }
done100(){ sudo grep -c 'Bootstrapped 100%' $C/tor/data/tor.log 2>/dev/null || true; }
ready(){ for i in $(seq 1 180); do n=$(done100); [ "${n:-0}" -ge ${1:-1} ] && return 0; sleep 1; done; echo "Tor never reached 100%"; exit 3; }
gui(){ (cd $app && as gui stdbuf -oL ./neroshop > $out/$1.gui.txt 2>&1 &) ; }
enabled(){ grep -c 'Tor is now enabled' $out/$1.gui.txt; }
shot(){ DISPLAY=:77 import -window root $out/$1.png; }
check(){ n=$(enabled $1); alive=$(pgrep -u gui -x neroshop | wc -l); [ "$n" = "$2" ] && [ $alive = 1 ] && r=PASS || { r=FAIL; fail=1; }; echo "RESULT $name $1: enabled=$n want=$2 window=$alive $r"; }

fresh; tor late; ready; sudo cat $C/tor/data/tor.log > $out/late.before.txt; gui late; sleep 25; pgrep -u gui -x neroshop >/dev/null || { echo 'the window did not open'; tail -5 $out/late.gui.txt; exit 4; }; shot late; sudo cat $C/tor/data/tor.log > $out/late.after.txt; check late 1
# the first start above left Tor's directory cache; keep it so that the next ones are quick
cleanup; gui stale; sleep 20; sudo wc -c $C/tor/data/tor.log; check stale 0
cleanup; : | as gui tee $C/tor/data/tor.log >/dev/null; gui first; sleep 12; check first 0; tor first; ready; sleep 6; shot first; check first 1
# Tor restarted by itself: a 100% from before, then a new session in the same log, also at 100% before the GUI opens
cleanup; echo "100% lines before: $(done100)"; n=$(done100); tor restart; ready $((n+1)); echo "100% lines now: $(done100), sessions: $(sudo grep -c 'opening log file' $C/tor/data/tor.log)"; gui restart; sleep 20; check restart ${late:-1}
cleanup; exit $fail
