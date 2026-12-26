#!/usr/bin/env bash
# run.sh <monerod> <escrow_regtest> <scenario> <output directory>
# Starts a private regtest daemon for one scenario and stops it again.
set -euo pipefail
monerod=$1; test_program=$2; scenario=$3; out=$4
port=${PORT:-28081}
mkdir -p "$out"
"$monerod" --regtest --offline --fixed-difficulty 1 --non-interactive --no-igd --no-zmq \
    --data-dir "$out/chain" --rpc-bind-ip 127.0.0.1 --rpc-bind-port "$port" \
    --p2p-bind-ip 127.0.0.1 --p2p-bind-port $((port + 1)) --log-file "$out/monerod.log" > "$out/monerod.out" 2>&1 &
daemon=$!
trap 'kill "$daemon" 2>/dev/null || true; wait "$daemon" 2>/dev/null || true' EXIT
up=no
for _ in $(seq 60); do
    if curl -fs --noproxy '*' "http://127.0.0.1:$port/get_height" > /dev/null; then up=yes; break; fi
    kill -0 "$daemon" 2>/dev/null || break
    sleep 1
done
if [ "$up" != yes ]; then echo "monerod did not start"; tail -n 30 "$out/monerod.out"; exit 1; fi
status=0
timeout "${LIMIT:-1500}" "$test_program" "$scenario" "http://127.0.0.1:$port" "$out/wallets" 2>&1 | tee "$out/result.txt" || status=$?
[ "$status" != 124 ] || echo "RESULT $scenario TIMEOUT"
exit "$status"
