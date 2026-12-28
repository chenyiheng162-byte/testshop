#!/usr/bin/env bash
# Invoked only inside the imported, temporary WSL2 distribution under unshare --net.
set -euo pipefail
ns=$(readlink /proc/self/ns/net)
[[ $ns != "$(readlink /proc/1/ns/net)" ]]
ip link set lo up
exec runuser -u beta -- env -i CROSS_UNSHARED_NETNS="$ns" HOME=/home/beta USER=beta LANG=C.UTF-8 PATH=/usr/bin:/bin \
    bash /opt/check/guest.sh "$1" linux "$2"
