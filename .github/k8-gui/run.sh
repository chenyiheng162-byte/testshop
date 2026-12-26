#!/bin/bash
# Inside a network namespace with loopback only: real neroshopd, real GUIs, fake resolver and SAM.
set -u
T=/tmp/k8; O=/tmp/k8out; W=/tmp/work; B=/tmp/bins
export HOME=/home/runner NS_WORK=$W
rm -rf $HOME/.config/neroshop $W; mkdir -p $W/img
python3 $T/mkimg.py $W/img
fail=0
/tmp/bins/monerod --regtest --offline --fixed-difficulty 1 --no-zmq --data-dir /tmp/monerod-$$ --rpc-bind-port 18081 --non-interactive > $O/monerod-$$.log 2>&1 & monerod=$!
gui() { # branch driver tag [args...]
    local b=$1 d=$2 tag=$3; shift 3
    mkdir -p $O/$b
    (cd $B/$b && NS_BENCH=$T/$d NS_SHOTS=$O/$b NS_TAG=$tag timeout -k 10 600 xvfb-run -a -s "-screen 0 1280x900x24" ./neroshop "$@") > $O/$b/$tag.log 2>&1
    local rc=$?
    echo "== $b $tag exit $rc"
    grep -E '^BENCH (PASS|FAIL|end|pictures|i2p)' $O/$b/$tag.log | cut -c1-600
    grep -E 'is not a type|not installed|Cannot assign|Binding loop|ReferenceError|TypeError|Segmentation|Cannot read property' $O/$b/$tag.log | sort | uniq -c | head -20
    { [ $rc = 0 ] && grep -q '^BENCH end failures=0' $O/$b/$tag.log; } || { fail=1; echo "FAIL $b $tag"; }
}
daemon_up() { # branch
    (cd $B/$1 && exec ./neroshopd) > $O/$1-daemon.log 2>&1 & daemon=$!
    for i in $(seq 90); do ss -ltn | grep -q ':50880' && break; sleep 1; done
    # keeps the daemon up between two runs of the GUI
    python3 -c 'import socket,time; s=socket.create_connection(("127.0.0.1",50880)); time.sleep(3000)' & hold=$!
}
daemon_down() { kill $hold $daemon 2>/dev/null; wait $daemon 2>/dev/null; }
fresh() { rm -rf $HOME/.config/neroshop $W/buyer* $W/seller* $W/data.json; }

# --- languages
fresh; daemon_up i18n
gui i18n setup.qml setup
cp -a $W/data.json $O/i18n/
gui i18n tour.qml tour
NS_EXPECT=zh_CN NS_NEXT=ja_JP gui i18n restart.qml restart1
NS_EXPECT=ja_JP gui i18n restart.qml restart2
sed -i 's/^language=.*/language=xx_XX/' $HOME/.config/neroshop/neroshop.conf
NS_EXPECT=en gui i18n restart.qml restart-unknown
daemon_down

# --- OpenAlias, against a resolver that only exists behind the SOCKS proxy
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj '/CN=k8 test CA' -keyout $W/ca.key -out $W/ca.pem 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj '/CN=resolver.test.example' -keyout $W/key.pem -out $W/csr.pem 2>/dev/null
openssl x509 -req -in $W/csr.pem -CA $W/ca.pem -CAkey $W/ca.key -CAcreateserial -days 2 -out $W/cert.pem \
    -extfile <(echo 'subjectAltName=DNS:resolver.test.example') 2>/dev/null
sudo cp $W/ca.pem /usr/local/share/ca-certificates/k8test.crt && sudo update-ca-certificates > /dev/null
fresh; : > $W/socks.log
# the daemons started above leave their tor running on the port the fake proxy needs
for p in $(ss -ltnp | grep '127.0.0.1:9052 ' | grep -o 'pid=[0-9]*' | cut -d= -f2); do kill $p; done; sleep 2
python3 $T/fakedns.py $W > $O/fakedns.log 2>&1 & dns=$!
daemon_up openalias
gui openalias setup.qml setup
python3 -c 'import json;print(json.load(open("/tmp/work/data.json"))["buyer"]["address"])' > $W/addr
NS_MODE=fake NS_ENDPOINT=https://resolver.test.example/dns-query NS_ALIAS=donate@example.org gui openalias alias.qml fake
cp $W/socks.log $W/https.log $O/openalias/
echo "== socks"; sort $W/socks.log | uniq -c; echo "== https"; cat $W/https.log
daemon_down; kill $dns

# --- images
fresh; daemon_up images
python3 $T/samlog.py $W/sam.log & sam=$!
: > $W/sam.log
gui images setup.qml setup
gui images images.qml default
n=$(wc -l < $W/sam.log); echo "SAM connections without --i2p-images: $n"; [ $n = 0 ] || fail=1
gui images images.qml with-flag --i2p-images
n=$(wc -l < $W/sam.log); echo "SAM connections with --i2p-images: $n"; [ $n -gt 0 ] || fail=1
kill $sam
# picture 0 damaged on disk, picture 1 gone, picture 2 untouched; the avatar damaged
python3 - <<'PY'
import json, pathlib, os
d = json.load(open('/tmp/work/data.json'))
root = pathlib.Path('/home/runner/.config/neroshop/datastore')
print('datastore', sorted(str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()))
for f in (root / 'listings' / d['sold'][0]).iterdir():
    f.write_bytes(b'\x89PNG\r\n\x1a\n' + os.urandom(400))
for f in (root / 'listings' / d['sold'][1]).iterdir():
    f.unlink()
for f in (root / 'users').rglob('*'):
    if f.is_file(): f.write_bytes(b'\xff\xd8\xff' + os.urandom(400))
PY
gui images images.qml damaged
gui images images.qml damaged-flag --i2p-images
daemon_down
kill $monerod
exit $fail
