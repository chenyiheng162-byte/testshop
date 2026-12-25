#!/bin/bash
# Runs the README Download commands, as written, in a clean ubuntu container; the app gets no network.
# $1 = ubuntu version, $2 = arch suffix, $3 = rounds
O=/tmp/out; mkdir -p $O; V=$1; A=$2; N=$3; R=$PWD
sudo apt-get update -q >/dev/null; sudo apt-get install -yq xvfb imagemagick x11-utils >/dev/null 2>&1
Xvfb :9 -ac -screen 0 1280x800x24 >/dev/null 2>&1 & sleep 2
sec=$(awk '/^## Download/{f=1;next} /^## /{f=0} f' README.md | tr -d '\r')
apt=$(echo "$sec" | grep '^sudo apt install' | sed 's/^sudo apt install/apt-get install -y/')
run=$(echo "$sec" | grep -E '^(tar |cd |\./)' | sed "s/24\.04-amd64/$V-$A/g")
echo "$apt"; echo "$run"
F=neroshop-v0.0.3-ubuntu_$V-$A-AppImage.tar.xz; mkdir -p /tmp/dl
curl -fsSL -o /tmp/dl/$F https://github.com/layters/testshop/releases/download/v0.0.3/$F || exit 1
sha256sum /tmp/dl/$F
# fuse3, a normal user and ca-certificates stand in for what a desktop already has
docker run --name base ubuntu:$V bash -c "apt-get update -q >/dev/null && apt-get install -yq fuse3 xz-utils >/dev/null 2>&1 && useradd -m u" || exit 1
docker commit base img-base >/dev/null
docker run --name full img-base bash -c "apt-get update -q >/dev/null && $apt >/tmp/apt.log 2>&1 || { tail -20 /tmp/apt.log; exit 1; }" || exit 1
docker commit full img-full >/dev/null
# the aarch64 archive unpacks to a folder without the -AppImage suffix
[ $A = aarch64 ] && run=$(echo "$run" | sed '/^cd /s/-AppImage$//')
# every shared library the three programs want but the README packages do not bring
cat > /tmp/dl/ldd.sh <<'L'
cd /tmp && tar -xf /dl/$1 && cd neroshop-*/ || exit 1
for a in *.AppImage; do mkdir /tmp/x-$a; (cd /tmp/x-$a && $OLDPWD/$a --appimage-extract >/dev/null); done
P=$(find /tmp/x-* -name '*.so*' -printf '%h\n' | sort -u | tr '\n' ':')
find /tmp/x-* -type f \( -name '*.so*' -o -perm -100 \) | while read f; do LD_LIBRARY_PATH=$P ldd $f 2>/dev/null; done | grep 'not found' | awk '{print $1}' | sort -u
L
docker run --rm -v /tmp/dl:/dl:ro img-full bash /dl/ldd.sh $F > $O/missing-libs.txt || fail_ldd=1
echo "== missing libraries:"; cat $O/missing-libs.txt
app() { # image name
  docker rm -f app >/dev/null 2>&1
  docker run -d -t --name app --network none --device /dev/fuse --cap-add SYS_ADMIN --security-opt apparmor:unconfined \
    -u u -w /home/u -e HOME=/home/u -e DISPLAY=:9 -v /tmp/.X11-unix:/tmp/.X11-unix -v /tmp/dl:/dl:ro $1 \
    bash -c "cp /dl/$F . && $run" >/dev/null
  sleep 45
  xwininfo -display :9 -root -tree | grep -ci 'neroshop' > $O/$2.win
  import -display :9 -window root $O/$2.png
  docker top app -eo pid,args | grep -E 'neroshop|tor -f' | grep -v 'bash -c' | cut -c1-120 > $O/$2.ps
  docker logs app > $O/$2.log 2>&1; docker rm -f app >/dev/null
}
result() { # name
  w=$(cat $O/$1.win); c=$(grep -c 'connected to neroshopd' $O/$1.log); e=$(grep -cE 'is not installed|Could not find the Qt platform plugin|error while loading shared|QQmlApplicationEngine failed' $O/$1.log)
  echo "RESULT $V-$A $1: windows=$w connected=$c errors=$e"; [ $w -gt 0 ] && [ $c -gt 0 ] && [ $e -eq 0 ]; }
fail=0; [ -n "$fail_ldd" -o -s $O/missing-libs.txt ] && fail=1
app img-base without-apt-line; result without-apt-line; head -5 $O/without-apt-line.log
for i in $(seq $N); do app img-full run$i; result run$i || fail=1; done
cat $O/run1.ps; head -c 2500 $O/run1.log
# every module imported by the v0.0.3 QML is present, including pages the start screen does not load
echo; git fetch -q --depth 1 https://github.com/layters/testshop 9832cecbc099e601a487d04d5851deb36d237ece && \
git grep -hE '^\s*import Qt' FETCH_HEAD -- qml | awk '{print $2, int($3)}' | sort -u | while read m v; do
  d=${m//.//}; case "$m $v" in "QtQuick 2") d=QtQuick.2;; "QtQuick.Window 2") d=QtQuick/Window.2;; "QtQuick.Controls 2") d=QtQuick/Controls.2;; esac
  docker run --rm img-full bash -c "ls /usr/lib/*/qt5/qml/$d/qmldir >/dev/null 2>&1" && echo "module $m $v: present" || echo "module $m $v: MISSING"
done | tee $O/modules.txt
grep -c present $O/modules.txt; grep -q MISSING $O/modules.txt && fail=1
[ -s $O/modules.txt ] || fail=1
exit $fail
