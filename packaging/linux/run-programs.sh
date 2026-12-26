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
    # Ctrl+C is what neroshopd handles, it stops its tor process then.
    kill -INT "$daemon"
    for _ in $(seq 30); do kill -0 "$daemon" 2>/dev/null || break; sleep 1; done
    if kill -0 "$daemon" 2>/dev/null; then echo "neroshopd ignored SIGINT for 30 s"; kill -KILL "$daemon"; fi
    wait "$daemon" || true
    pkill -x tor && echo "tor was still running after neroshopd ended" || true
    for _ in $(seq 30); do listening || break; sleep 1; done
    # The offscreen platform has no OpenGL, so use Qt's software renderer here.
    export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
else
    Xvfb :99 -screen 0 1280x800x24 -nolisten tcp > /out/xvfb.log 2>&1 &
    export DISPLAY=:99
    sleep 3
fi

# The launcher starts neroshopd itself.
stdbuf -oL -eL neroshop > "/out/client-$mode.log" 2>&1 &
client=$!
sleep 30
if ! kill -0 "$client" 2>/dev/null; then
    status=0; wait "$client" || status=$?
    cat "/out/client-$mode.log"
    # Run it again under a debugger if there is one, to see where it stops.
    if command -v gdb > /dev/null; then
        pkill -x neroshopd || true; pkill -x tor || true; sleep 3
        # To a file: neroshopd and tor keep a pipe open after gdb has ended.
        (cd /usr/lib/neroshop && timeout 90 gdb -batch -ex run -ex bt ./neroshop) > "/out/gdb-$mode.log" 2>&1 || true
        grep -v -E '\[Tor\]|bootstrap|Thread 0x' "/out/gdb-$mode.log" | tail -n 40
    fi
    fail "the client exited (status $status)"
fi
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
    # "New user?" on the first page
    xdotool mousemove 511 536 click 1
    sleep 5
    import -window root /out/register-page.png
    # A throwaway wallet, only inside this container and without any network.
    xdotool mousemove 500 244 click 1 type --delay 30 'test-only'
    xdotool mousemove 500 304 click 1 type --delay 30 'test-only'
    xdotool mousemove 576 440 click 1
    sleep 15
    import -window root /out/keys-page.png
    kill -0 "$client" || fail "the client exited while creating a wallet"
    # The arrow next to the seed words leads to the registration page.
    xdotool mousemove 973 340 click 1
    sleep 5
    import -window root /out/account-page.png
    xdotool mousemove 511 478 click 1
    sleep 20
    import -window root /out/home-page.png
    kill -0 "$client" || fail "the client exited after registering"
    # The clicks are at fixed positions, so check that they did register an account.
    compgen -G "$HOME/.config/neroshop/keys/*.key" > /dev/null || fail "no account keys, registration did not happen"
    echo "registered a throwaway account"
fi
kill "$client"
pkill -x neroshopd || true
