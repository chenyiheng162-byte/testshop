#!/usr/bin/env bash
# run.sh <monerod> <bin dir> <blocks> <out dir>: private regtest daemon, mine to the test wallet, measure, stop.
set -euo pipefail
monerod=$1; bin=$2; blocks=$3; out=$4; port=28081
mkdir -p "$out"
"$monerod" --regtest --offline --fixed-difficulty 1 --non-interactive --no-igd --no-zmq \
    --data-dir "$out/chain" --rpc-bind-ip 127.0.0.1 --rpc-bind-port $port \
    --p2p-bind-ip 127.0.0.1 --p2p-bind-port $((port + 1)) --log-file "$out/monerod.log" > "$out/monerod.out" 2>&1 &
daemon=$!
trap 'kill "$daemon" 2>/dev/null || true; wait "$daemon" 2>/dev/null || true' EXIT
for _ in $(seq 60); do curl -fs --noproxy '*' "http://127.0.0.1:$port/get_height" > /dev/null && break; sleep 1; done
export QT_QPA_PLATFORM=offscreen
r() {
    local status=0
    timeout 1500 "$@" 2>"$out/stderr.txt" | grep --line-buffered '^RESULT' | tee -a "$out/result.txt" || status=$?
    [ "$status" = 0 ] && return 0
    echo "RESULT FAILED ($status): $*" | tee -a "$out/result.txt"; tail -n 20 "$out/stderr.txt"
    timeout 600 gdb -batch -ex run -ex 'thread apply all bt 25' --args "$@" 2>&1 | grep -v '^\[' | tail -n 150
    exit 1
}
start=$(date +%s)
r "$bin/real_new" mine "http://127.0.0.1:$port" "$out/seed" "$blocks"
echo "mining took $(($(date +%s) - start)) s"
for i in 1 2 3; do
    for mode in none app; do r "$bin/real_new" sync $port "$out/seed" "$blocks" $mode; done
done
r "$bin/real_old" sync $port "$out/seed" "$blocks" none
