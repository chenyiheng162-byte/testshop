#!/bin/bash
# fork only: the static tor binary against the real Tor network.
# usage: net.sh <tor binary> <out dir>
set -u
TOR=$1; O=$2; mkdir -p $O; fail=0
check() { if eval "$2"; then echo "PASS $1"; else echo "FAIL $1"; fail=1; fi; }
file $TOR; ls -l $TOR
readelf -W -h -l -d $TOR > $O/readelf.txt
check "ELF has no interpreter and no NEEDED entry" "! grep -qE 'INTERP|NEEDED' $O/readelf.txt"
ldd $TOR 2>&1 | tee $O/ldd.txt
check "ldd reports a static binary" "grep -qE 'not a dynamic executable|statically linked' $O/ldd.txt"
$TOR --version | tee $O/version.txt
work=$(mktemp -d); touch $work/torrc
start=$(date +%s)
$TOR -f $work/torrc --DataDirectory $work/data --SocksPort 127.0.0.1:19050 --Log "notice stdout" > $O/tor.log 2>&1 & pid=$!
for i in $(seq 180); do grep -q 'Bootstrapped 100%' $O/tor.log && break; sleep 1; done
echo "bootstrap seconds: $(( $(date +%s) - start ))"
grep -E 'Bootstrapped|warn|err' $O/tor.log | head -30
check "bootstrapped to 100%" "grep -q 'Bootstrapped 100%' $O/tor.log"
p="--socks5-hostname 127.0.0.1:19050 -sS --max-time 90 --retry 3 --retry-all-errors"
curl $p https://check.torproject.org/api/ip > $O/https.json; cat $O/https.json; echo
check "HTTPS over Tor, check.torproject.org says IsTor" "grep -q '\"IsTor\":true' $O/https.json"
onion=http://2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion/
code=$(curl $p -o $O/onion.html -w '%{http_code}' $onion); echo "onion status $code, $(wc -c < $O/onion.html) bytes"
check "torproject.org onion answers over Tor" "[[ $code =~ ^(200|301|302)$ ]]"
kill $pid; wait $pid
exit $fail
