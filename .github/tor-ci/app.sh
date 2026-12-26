#!/bin/bash
# fork only: the real neroshop GUI and neroshopd with the bundled tor, as a user
# of their own, with kernel counters for every packet that user sends.
# usage (root): app.sh <new build dir> <gui-base build dir> <out dir>
set -u
NEW=$1; BASE=$2; O=$3; mkdir -p $O; chmod 777 $O
fail=0
note() { echo "$*" | tee -a $O/summary.txt; }
check() { if eval "$2"; then note "PASS $1"; else note "FAIL $1"; fail=1; fi; }
H=/home/nero
id nero >/dev/null 2>&1 || useradd -m nero
getent group torout >/dev/null || groupadd torout
command -v tor && { echo "a system tor is installed, scenarios would be meaningless"; exit 1; }

install_app() { # <dir> : fresh copy; the bundled tor runs with group torout so its packets can be told apart
    rm -rf /opt/nero; mkdir -p /opt/nero; cp -r $1/. /opt/nero/; chmod -R a+rX /opt/nero
    if [ -e /opt/nero/tor/tor ]; then chgrp torout /opt/nero/tor/tor; chmod 2755 /opt/nero/tor/tor; fi
}

# tor: packets of the bundled tor. dns: name lookups by anything else.
# direct: everything else that leaves loopback.
for ipt in iptables ip6tables; do
    $ipt -N NERO; $ipt -A OUTPUT -m owner --uid-owner nero -j NERO
    $ipt -A NERO -m owner --gid-owner torout -m comment --comment tor -j RETURN
    $ipt -A NERO -p udp --dport 53 -m comment --comment dns
    $ipt -A NERO -p tcp --dport 53 -m comment --comment dns
    $ipt -A NERO -o lo -j RETURN
    $ipt -A NERO -m limit --limit 5/s -j LOG --log-prefix "NERODIRECT "
    $ipt -A NERO -m comment --comment direct
done
count() { (iptables -L NERO -v -n -x; ip6tables -L NERO -v -n -x) | awk -v t="/* $1 */" 'index($0,t){n+=$1} END{print n+0}'; }
zero() { iptables -Z NERO; ip6tables -Z NERO; }
block_tor() { for i in iptables ip6tables; do $i -I NERO 1 -m owner --gid-owner torout -j REJECT; done; }
unblock_tor() { for i in iptables ip6tables; do $i -D NERO -m owner --gid-owner torout -j REJECT; done; }

Xvfb :99 -ac -screen 0 1400x900x24 >/dev/null 2>&1 & xvfb=$!
sleep 2; export DISPLAY=:99; openbox >/dev/null 2>&1 & wm=$!
sleep 1

mine() { pgrep -u nero; }
procs() { for p in $(mine); do echo "$p ppid=$(ps -o ppid= -p $p | tr -d ' ') exe=$(readlink /proc/$p/exe) :: $(tr '\0' ' ' < /proc/$p/cmdline)"; done; }
tors() { for p in $(mine); do case "$(readlink /proc/$p/exe)" in */tor) echo $p;; esac; done; }
socks_ports() { for p in $(tors); do tr '\0' '\n' < /proc/$p/cmdline | sed -n '/^--SocksPort$/{n;s/.*://p}'; done; }
alive_app() { for p in $(mine); do case "$(readlink /proc/$p/exe)" in */neroshop|*/neroshopd|*/tor) return 0;; esac; done; return 1; }

reset() {
    for p in $(mine); do kill -9 $p 2>/dev/null; done; sleep 1
    rm -rf $H/.config/neroshop $H/.cache $H/neroshop; zero
}
gui_pid() { for p in $(mine); do case "$(readlink /proc/$p/exe)" in */neroshop) echo $p; return;; esac; done; }
start_gui() { # <tag>
    tag=$1
    tcpdump -i lo -U -s 0 -w $O/$tag-lo.pcap 'tcp' >/dev/null 2>&1 & dump=$!
    sleep 1
    (cd /opt/nero && exec sudo -u nero env -i PATH=$PATH HOME=$H DISPLAY=:99 QT_QUICK_BACKEND=software ./neroshop) > $O/$tag-gui.log 2>&1 &
    sleep 3
    gui=$(gui_pid)
}
snapshot() { # <tag>
    check "the GUI is still running ($1)" '[ -n "$(gui_pid)" ]'
    procs > $O/$tag-procs.txt; ss -tnap > $O/$tag-ss.txt
    import -window root $O/$tag.png 2>/dev/null
    kill $dump 2>/dev/null; wait $dump 2>/dev/null
    strings -n 4 $O/$tag-lo.pcap | grep -oE '[a-z0-9.-]+\.(com|io|org|fail|net|onion|cash|me)\b' | sort | uniq -c > $O/$tag-hosts.txt
    echo "--- $tag processes"; cat $O/$tag-procs.txt
    echo "--- $tag names seen on loopback (SOCKS requests)"; cat $O/$tag-hosts.txt
    echo "--- $tag packets: tor=$(count tor) dns=$(count dns) direct=$(count direct)"
}
wait_gone() { # seconds; prints how long it took
    local start=$(date +%s)
    while alive_app; do
        [ $(( $(date +%s) - start )) -ge $1 ] && { procs; return 1; }
        sleep 1
    done
    echo "all processes gone after $(( $(date +%s) - start ))s"
}
close_window() {
    wmctrl -l -p
    id=$(wmctrl -l -p | awk -v p="$gui" '$3==p{print $1; exit}')
    [ -n "$id" ] && wmctrl -i -c $id
}
onion=http://2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion/
through() { # <port> <tag> : the proxy the application started really reaches the network
    local p="--socks5-hostname 127.0.0.1:$1 -sS --max-time 90 --retry 8 --retry-delay 5 --retry-all-errors"
    local a=$(curl $p https://check.torproject.org/api/ip) c=$(curl $p -o /dev/null -w '%{http_code}' $onion)
    note "  port $1: $a onion=$c"
    [[ $a == *'"IsTor":true'* && $c =~ ^(200|301|302)$ ]]
}

note "== counter control: a direct request as this user must be counted"
zero; sudo -u nero curl -sS -o /dev/null --max-time 30 https://example.com
note "  dns=$(count dns) direct=$(count direct)"
check "counters see a direct request" '[ $(count direct) -gt 0 ] && [ $(count dns) -gt 0 ]'

note "== 1. no system tor, open network"
reset; install_app $NEW; start_gui fresh; sleep 100
ports=$(socks_ports); note "  tor processes: $(tors | wc -l), SOCKS ports: $(echo $ports)"
check "a bundled tor was started" 'grep -q "exe=/opt/nero/tor/tor" <(procs)'
for port in $ports; do check "HTTPS and onion through the app's tor on $port" "through $port fresh"; done
sleep 20; snapshot fresh
note "  packets tor=$(count tor) dns=$(count dns) direct=$(count direct)"
check "nothing but tor left the machine" '[ $(count direct) = 0 ] && [ $(count dns) = 0 ] && [ $(count tor) -gt 0 ]'
check "the app asked the proxy for its services by name" 'grep -qE "coingecko|monero\.fail|coinmarketcap|cointelegraph|cryptorank|coincodex|jsdelivr|fawazahmed|kraken" $O/fresh-hosts.txt'
close_window
check "closing the window leaves no process (GUI pid $gui)" 'wait_gone 120'

note "== 2. ports 9050 and 9052 taken by something that is not tor"
reset; install_app $NEW
python3 -c 'import socket,time
s=[socket.create_server(("127.0.0.1",p)) for p in (9050,9052)]
time.sleep(600)' & busy=$!
start_gui busy; sleep 100
ports=$(socks_ports); note "  tor processes: $(tors | wc -l), SOCKS ports: $(echo $ports)"
check "tor moved off the busy ports" '[ -n "$ports" ] && ! echo "$ports" | grep -qE "^(9050|9052)$"'
for port in $ports; do check "HTTPS and onion through port $port" "through $port busy"; done
snapshot busy
check "nothing but tor left the machine" '[ $(count direct) = 0 ] && [ $(count dns) = 0 ]'
close_window; check "no process left" 'wait_gone 120'; kill $busy

note "== 3. the GUI is killed, not closed"
reset; install_app $NEW; start_gui crash; sleep 45
check "the GUI is running (crash)" '[ -n "$gui" ]'
note "  tor processes before: $(tors | wc -l)"; kill $dump; kill -9 $gui
check "no process left after kill -9 of the GUI" 'wait_gone 150'

note "== 4. tor runs but cannot reach the network"
reset; install_app $NEW; block_tor; start_gui blocked; sleep 150
note "  tor processes: $(tors | wc -l)"
snapshot blocked
note "  packets tor(rejected)=$(iptables -L NERO -v -n -x | awk '/REJECT/{print $1}') dns=$(count dns) direct=$(count direct)"
check "no direct packet while tor cannot connect" '[ $(count direct) = 0 ] && [ $(count dns) = 0 ]'
close_window; check "no process left" 'wait_gone 150'; unblock_tor

note "== 5. tor exits at once"
reset; install_app $NEW
sudo -u nero mkdir -p $H/.config/neroshop/tor
printf '#!/bin/sh\nexit 1\n' | sudo -u nero tee $H/.config/neroshop/tor/tor >/dev/null
chmod 755 $H/.config/neroshop/tor/tor
start_gui exits; sleep 120; snapshot exits
check "no direct packet when tor exits" '[ $(count direct) = 0 ] && [ $(count dns) = 0 ]'
close_window; check "no process left" 'wait_gone 120'

note "== 6. no tor anywhere"
reset; install_app $NEW; rm -rf /opt/nero/tor; start_gui none; sleep 120; snapshot none
check "no direct packet without any tor" '[ $(count direct) = 0 ] && [ $(count dns) = 0 ]'
close_window; check "no process left" 'wait_gone 120'

note "== 7. control: gui-base (before this branch) without tor"
reset; install_app $BASE; start_gui base; sleep 60; snapshot base
note "  gui-base without tor: dns=$(count dns) direct=$(count direct)"

note "== 8. a system tor is already running on 9050"
reset
apt-get install -yq tor >/dev/null
for i in $(seq 120); do curl -s --socks5-hostname 127.0.0.1:9050 --max-time 10 https://check.torproject.org/api/ip | grep -q true && break; sleep 2; done
ss -ltnp | grep 9050
install_app $NEW; start_gui system; sleep 90
note "  tor processes of the app: $(tors | wc -l), SOCKS ports: $(echo $(socks_ports))"
snapshot system
check "the GUI started no proxy tor of its own" '[ ! -e $H/.config/neroshop/tor/proxy ]'
check "nothing but tor left the machine" '[ $(count direct) = 0 ] && [ $(count dns) = 0 ]'
check "the app's requests used the system tor on 9050" 'tcpdump -r $O/system-lo.pcap -A "tcp dst port 9050" 2>/dev/null | grep -qE "coingecko|monero\.fail|coinmarketcap|cointelegraph|cryptorank|coincodex|jsdelivr|fawazahmed|kraken"'
close_window; check "no process left (the system tor stays)" 'wait_gone 120'
check "the system tor is still running" 'ss -ltn | grep -q "127.0.0.1:9050"'

reset; kill $wm $xvfb
dmesg | grep NERODIRECT | head -40 > $O/direct-packets.txt
chmod -R a+rX $O
echo; cat $O/summary.txt
exit $fail
