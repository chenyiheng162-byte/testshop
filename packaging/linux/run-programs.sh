#!/usr/bin/env bash
# Runs inside the test container, see test-install.sh.
set -euo pipefail
mode=$1
cd "$HOME"

fail() { echo "FAIL: $*"; exit 1; }
# Look at the socket table instead of connecting: neroshopd exits when its first
# local client disconnects. 50880 is C6C0, state 0A is LISTEN.
listening() { grep -q ':C6C0 00000000:0000 0A' /proc/net/tcp; }

if [[ $mode == offscreen ]]; then
    # Line-buffered, so the log survives if the daemon dies.
    stdbuf -oL -eL neroshopd > /out/neroshopd.log 2>&1 &
    daemon=$!
    for _ in $(seq 60); do listening && break; kill -0 "$daemon" 2>/dev/null || break; sleep 1; done
    if ! listening; then
        status=running
        kill -0 "$daemon" 2>/dev/null || { status=0; wait "$daemon" || status=$?; }
        cat /out/neroshopd.log
        fail "neroshopd does not accept local connections (status: $status)"
    fi
    sleep 5
    kill -0 "$daemon" || { cat /out/neroshopd.log; fail "neroshopd exited"; }
    echo "neroshopd is running and listens on 127.0.0.1:50880"
    kill "$daemon"; wait "$daemon" || true
    for _ in $(seq 30); do listening || break; sleep 1; done
    export QT_QPA_PLATFORM=offscreen
else
    Xvfb :99 -screen 0 1280x800x24 -nolisten tcp > /out/xvfb.log 2>&1 &
    export DISPLAY=:99
    sleep 3
fi

# The launcher starts neroshopd itself.
stdbuf -oL -eL neroshop > "/out/client-$mode.log" 2>&1 &
client=$!
sleep 30
kill -0 "$client" 2>/dev/null || { cat "/out/client-$mode.log"; fail "the client exited"; }
listening || { cat "/out/client-$mode.log"; fail "the client did not start neroshopd"; }
if grep -E 'module .* is not installed|is not a type|cannot load library|Toast object not found|Component creation error' "/out/client-$mode.log"; then
    fail "the client could not load part of its interface"
fi
echo "client is running ($mode)"
if [[ $mode == xvfb ]]; then
    window=$(xdotool search --onlyvisible --name neroshop | head -n1) || fail "no neroshop window"
    xdotool windowmove "$window" 0 0
    sleep 2
    import -window root /out/first-page.png
fi
kill "$client"
pkill -x neroshopd || true
