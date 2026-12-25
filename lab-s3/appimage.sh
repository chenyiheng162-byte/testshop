#!/bin/bash
# everything that starts neroshop runs in a network namespace that only has loopback, so nothing reaches the public nodes
O=/tmp/out; mkdir -p $O; U=$(id -un)
step() { echo; echo "######## $*"; }
printf '#!/bin/sh\nexit 101\n' | sudo tee /usr/sbin/policy-rc.d >/dev/null; sudo chmod +x /usr/sbin/policy-rc.d
sudo apt-get update -q >/dev/null; sudo apt-get install -yq xvfb imagemagick x11-utils xdotool >/dev/null 2>&1
step "machine"; . /etc/os-release; echo $PRETTY_NAME; dpkg -l | grep -iE 'fuse|qt5| tor |libxcb' | awk '{print $1,$2,$3}'; which tor
step "download and unpack"
cd ~; F=neroshop-v0.0.3-ubuntu_$1-AppImage.tar.xz
curl -fsSLO https://github.com/layters/testshop/releases/download/v0.0.3/$F; sha256sum $F
tar -xvf $F; find . -newer $F -maxdepth 3 -name '*' -path '*eroshop*' | head -30; find . -iname '*.AppImage' -exec ls -l {} \; ; find . -iname '*.AppImage' -exec file {} \;
D=$(dirname "$(find ~ -iname '*.AppImage' | head -1)"); cd "$D"; pwd; ls -la
G=neroshop.AppImage; N=$(ls | grep -iE '^neroshopd.*AppImage$' | head -1); echo "gui=$G daemon=$N"
iso() { sudo unshare -n -- bash -c "ip link set lo up; exec sudo -u $U env HOME=$HOME DISPLAY=:9 PATH=$PATH bash -c \"\$0\"" "$1"; }
Xvfb :9 -screen 0 1280x800x24 >/dev/null 2>&1 & sleep 2
state() { echo "-- processes"; pgrep -af 'eroshop|/tor ' | grep -v 'sudo\|unshare\|bash -c\|appimage.sh' | cut -c1-160; import -display :9 -window root $O/$1.png; }
stopall() { for p in $(pgrep -f 'neroshop.*AppImage|mount_nerosh|/usr/bin/tor -f'); do [ $p != $$ ] && sudo kill $p 2>/dev/null; done; sleep 3; for p in $(pgrep -f 'mount_nerosh|/usr/bin/tor -f'); do sudo kill -9 $p 2>/dev/null; done; sleep 1; }
gui() { # name, cwd, command
  step "$1: cd $2; $3"; rm -rf ~/.config/neroshop
  (iso "cd '$2'; timeout 60 script -qec \"$3\" /dev/null; echo exit code \$?" > $O/$1.log 2>&1) & sleep 40; state $1
  P=$(pgrep -f 'usr/bin/neroshopd|neroshopd$' | tail -1); [ -n "$P" ] && { echo "-- listening (daemon pid $P)"; sudo nsenter -t $P -n ss -ltnup | cut -c1-140; }
  sleep 22; echo "-- after the window is closed"; pgrep -af "neroshopd|/tor -f" | cut -c1-120; stopall; echo "-- log"; head -c 3500 $O/$1.log; echo; echo ...; tail -c 900 $O/$1.log; }
step "without execute permission"; chmod -x *.AppImage; ./$G --help; echo "exit $?"
chmod +x *.AppImage
step "no libfuse2: daemon --version"; dpkg -l libfuse2t64 libfuse2 2>/dev/null | tail -2; iso "cd '$D'; timeout 20 ./$N --version; echo exit \$?"
if ! iso "cd '$D'; timeout 20 ./$N --version >/dev/null 2>&1"; then
  step "with libfuse2t64"; sudo apt-get install -yq libfuse2t64 | tail -2; iso "cd '$D'; timeout 20 ./$N --version; echo exit \$?"
fi

step "what is inside"; mkdir ~/x; for a in $G $N; do (cd ~/x && rm -rf squashfs-root AppDir; "$D/$a" --appimage-extract >/dev/null 2>&1; R=$(ls -d */ | head -1); echo "== $a"; find $R -type d | head -40; find $R -name '*.so*' | sed 's|.*/||' | sort | tr '\n' ' ' | cut -c1-6000; echo; find $R -name '*asan*' -o -name 'libqxcb*' -o -name qmldir | head -30); done
gui notor "$D" "./$G"
q() { sudo apt-get install -yq "$@" >/tmp/apt.log 2>&1; echo "apt install $* -> $? ($(grep -c '^Setting up' /tmp/apt.log) packages)"; }
q tor; pgrep -x tor; tor --version | head -1
gui tor "$D" "./$G"
q qml-module-qt-labs-platform qml-module-qtquick-controls qml-module-qtquick-controls2 qml-module-qtquick-shapes qml-module-qtquick-dialogs
dpkg -l | grep -E 'qml-module|libqt5gui' | awk '{print $2,$3}'
gui readme-qml "$D" "./$G"
if ! pgrep -x xx >/dev/null && grep -q 'is not installed' $O/readme-qml.log; then q qml-module-qtgraphicaleffects; gui effects "$D" "./$G"; fi
gui othercwd "$HOME" "$D/$G"
step "daemon first, then the window"; rm -rf ~/.config/neroshop
(iso "cd '$D'; (timeout 80 script -qec ./$N /dev/null > $O/daemon.log 2>&1; echo daemon exit \$? >> $O/daemon.log) & sleep 25; timeout 45 script -qec ./$G /dev/null; echo exit code \$?" > $O/first.log 2>&1) & sleep 55; state first; sleep 20; stopall; head -c 2500 $O/first.log; echo; echo "-- daemon"; head -c 2500 $O/daemon.log
ls -la $O
