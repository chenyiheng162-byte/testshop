#!/bin/bash
# With the real network: one lookup through real Tor, then a picture between two GUIs over real I2P.
set -u
T=/tmp/k8; O=/tmp/k8out; W=/tmp/work; B=/tmp/bins
export HOME=/home/runner NS_WORK=$W
rm -rf $HOME/.config/neroshop /home/runner/k8b $W; mkdir -p $W/img
python3 $T/mkimg.py $W/img
fail=0
/tmp/bins/monerod --regtest --offline --fixed-difficulty 1 --no-zmq --data-dir /tmp/monerod-$$ --rpc-bind-port 18081 --non-interactive > $O/monerod-$$.log 2>&1 & monerod=$!
gui() { # branch driver tag home limit [args...]
    local b=$1 d=$2 tag=$3 h=$4 limit=$5; shift 5
    mkdir -p $O/$b
    (cd $B/$b && HOME=$h NS_BENCH=$T/$d NS_SHOTS=$O/$b NS_TAG=$tag timeout -k 10 $limit xvfb-run -a -s "-screen 0 1280x900x24" ./neroshop "$@") > $O/$b/$tag.log 2>&1
    local rc=$?
    echo "== $b $tag exit $rc"
    grep -E '^BENCH (PASS|FAIL|end|i2p)' $O/$b/$tag.log | cut -c1-600
    { [ $rc = 0 ] && grep -q '^BENCH end failures=0' $O/$b/$tag.log; } || { fail=1; echo "FAIL $b $tag"; }
}
daemon_up() {
    (cd $B/$1 && exec ./neroshopd) > $O/$1-net-daemon.log 2>&1 & daemon=$!
    for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
    python3 -c 'import socket,time; s=socket.create_connection(("127.0.0.1",50880)); time.sleep(3000)' & hold=$!
}
daemon_down() { kill $hold $daemon 2>/dev/null; wait $daemon 2>/dev/null; }

tor --SocksPort 9052 --DataDirectory /tmp/tor-k8 --Log 'notice file /tmp/k8out/tor.log' > /dev/null 2>&1 & torpid=$!
for i in $(seq 180); do grep -q 'Bootstrapped 100%' /tmp/k8out/tor.log 2>/dev/null && break; sleep 1; done
grep 'Bootstrapped 100%' /tmp/k8out/tor.log || { echo "FAIL tor did not bootstrap"; fail=1; }
daemon_up openalias
gui openalias setup.qml net-setup $HOME 600
XMR=888tNkZrPN6JsEgekjMnABU4TBzc2Dt29EPAvkRxbANsAnjyPbb3iQ1YBRk1UXcdRsiKc9dhwMVgN5S9cQUiyoogDavup3H
NS_MODE=stagenet NS_ENDPOINT=https://cloudflare-dns.com/dns-query NS_ALIAS=donate.getmonero.org \
  gui openalias alias.qml tor-stagenet $HOME 400
# the client is built for stagenet; a mainnet wallet for the same dialog to accept the real record
rm -rf $HOME/.config/neroshop $W/buyer* $W/seller* $W/data.json
daemon_down; daemon_up openalias
NS_NETWORK=mainnet gui openalias setup.qml net-setup-mainnet $HOME 600
ok=1
for ep in https://cloudflare-dns.com/dns-query https://dns.google/dns-query; do
    before=$fail; fail=0
    NS_NETWORK=mainnet NS_MODE=tor NS_ENDPOINT=$ep NS_ALIAS=donate.getmonero.org NS_EXPECT=$XMR \
      gui openalias alias.qml tor-$(echo $ep | cut -d/ -f3) $HOME 400
    [ $fail = 0 ] && ok=0; fail=$before
done
[ $ok = 0 ] || fail=1
daemon_down; kill $torpid

# --- two GUIs, one picture, over the real I2P network
rm -rf $HOME/.config/neroshop $W/buyer* $W/seller* $W/data.json
curl -fsSLO --output-dir /tmp https://github.com/PurpleI2P/i2pd/releases/download/3.0.0/i2pd_3.0.0-1jammy1_amd64.deb
curl -fsSLO --output-dir /tmp https://github.com/PurpleI2P/i2pd/releases/download/3.0.0/SHA512SUMS
(cd /tmp && grep '\*i2pd_3.0.0-1jammy1_amd64.deb$' SHA512SUMS | sha512sum -c -) || exit 1
sudo apt-get install -yq /tmp/i2pd_3.0.0-1jammy1_amd64.deb > /dev/null
sudo systemctl stop i2pd 2>/dev/null
mkdir -p /tmp/i2pd
/usr/bin/i2pd --datadir=/tmp/i2pd --certsdir=/usr/share/i2pd/certificates --conf=/dev/null --tunconf=/dev/null --sam.enabled=true --log=file --logfile=$O/i2pd.log --loglevel=warn > $O/i2pd.out 2>&1 & i2p=$!
sleep 90; python3 $T/samprobe.py; sleep 240; python3 $T/samprobe.py; ss -ltn | grep -q ':7656' || { echo "FAIL no SAM"; tail -20 $O/i2pd.out $O/i2pd.log; fail=1; }
daemon_up images
gui images setup.qml i2p-setup $HOME 600
gui images i2p_a.qml i2p-publisher $HOME 2000 --i2p-images & a=$!
for i in $(seq 400); do [ -f $W/published ] && break; sleep 1; done
mkdir -p /home/runner/k8b
gui images i2p_b.qml i2p-viewer /home/runner/k8b 1100 --i2p-images
grep -q '^BENCH end failures=0' $O/images/i2p-viewer.log || fail=1
touch $W/done; wait $a
grep -E '^BENCH (PASS|FAIL|end)' $O/images/i2p-publisher.log
grep -h 'I2P image' $O/images/i2p-*.log | sort | uniq -c
daemon_down; kill $i2p
kill $monerod
exit $fail
