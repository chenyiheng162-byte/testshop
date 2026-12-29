#!/bin/bash
# Inside the throw-away WSL guest, as root: guest.sh prepare REPO APPS_TGZ | guest.sh run REPO MODE OUT
set -eu
export DEBIAN_FRONTEND=noninteractive
if [[ $1 == prepare ]]; then
    apt-get update -q >/dev/null
    apt-get install -yq qml-module-qt-labs-platform qml-module-qtquick2 qml-module-qtquick-controls qml-module-qtquick-controls2 qml-module-qtquick-shapes qml-module-qtquick-dialogs qml-module-qtquick-layouts qml-module-qtquick-window2 qml-module-qtquick-templates2 qml-module-qtgraphicaleffects qtbase5-dev qtdeclarative5-dev libqt5test5 xvfb openbox imagemagick x11-utils libgl1-mesa-dri fonts-dejavu-core iproute2 iptables gdb strace python3-protobuf libunbound8 libzmq5 libhidapi-libusb0 libcurl4 >/dev/null
    apt-get install -yq libprotobuf-dev libsodium-dev libunwind-dev libpgm-dev libboost-{chrono,date-time,filesystem,locale,program-options,regex,serialization,system,thread}-dev >/dev/null
    tar -C /opt -xzf "$3"
    cp -r "$2/ci/pub" /opt/pub
    install -m 755 "$2/ci/pub/faketor" /usr/bin/tor
else
    mkdir -p /tmp/out
    umount /tmp/.X11-unix 2>/dev/null || true
    rm -rf /tmp/.X11-unix; mkdir -m 1777 /tmp/.X11-unix
    status=0
    timeout 3000 python3 -u /opt/pub/flows.py "$3" /opt/apps /tmp/out 2> >(tee /tmp/err | grep --line-buffered '^STEP') > /tmp/console.log || status=$?
    sleep 2
    cp /tmp/console.log /tmp/err /tmp/out/ || true
    rm -f /tmp/out/monerod-*.log
    cp -r /tmp/out/. "$4/"
    exit $status
fi
