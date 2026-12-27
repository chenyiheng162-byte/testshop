#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
# No fallback to the host network. The PID namespace also owns all test children.
exec nice -n 15 unshare --user --map-root-user --net --pid --fork --kill-child -- sh -ec '
    ip link set dev lo up
    exec /usr/bin/python3 -I cloud/images.py
'
