#!/usr/bin/env bash
# Usage: bash lab/run.sh build-directory output-directory [--nodes 80 --keys 300 --seed 417 --settle 5]
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
build=$(cd "${1:?expected lab build directory}" && pwd)
out=${2:?expected fresh output directory}
shift 2
if [[ -d "$build/republish" ]]; then
    set -- "$@" --republish "$build/republish/build/neroshopd"
fi
(cd "$build" && sha256sum --check binaries.sha256)
[[ $(id -u) -ne 0 ]] || { echo 'Run as the non-root runner with sudo access' >&2; exit 1; }
# A private PID namespace also tears down children on cancellation or timeout.
# Drop privileges after bringing up the sole interface. No host fallback.
exec sudo -n unshare --net --pid --fork --kill-child --mount-proc \
  bash -euc '
    ip link set dev lo up
    uid=$1 gid=$2 origin=$3
    shift 3
    exec setpriv --reuid="$uid" --regid="$gid" --clear-groups --no-new-privs \
      env LAB_PARENT_NET="$origin" nice -n 15 python3 -B "$@"
  ' _ "$(id -u)" "$(id -g)" "$(readlink /proc/self/ns/net)" \
    "$lab/bench.py" "$@" --main "$build/main/build/neroshopd" \
    --lookup "$build/lookup/build/neroshopd" --output "$out"
