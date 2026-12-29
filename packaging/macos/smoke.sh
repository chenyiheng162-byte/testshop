#!/bin/bash
# Fork only. Run on a fresh Mac with no other neroshop or Tor processes.
set -euo pipefail
out=$PWD/out
bin=$APP/Contents/MacOS
cd "$RUNNER_TEMP"
cat > loopback.sb <<'SB'
(version 1)
(allow default)
(deny network-outbound (remote ip "*:*"))
(allow network-outbound (remote ip "localhost:*"))
(deny network-bind (local ip "*:*"))
(allow network-bind (local ip "localhost:*"))
SB

cat > window.swift <<'SWIFT'
import AppKit
import ApplicationServices

let pid = pid_t(CommandLine.arguments[1])!
if CommandLine.arguments[2] == "close" {
    let app = AXUIElementCreateApplication(pid)
    var windows: CFTypeRef?
    var button: CFTypeRef?
    if AXUIElementCopyAttributeValue(app, kAXWindowsAttribute as CFString, &windows) == .success,
       let window = (windows as? [AXUIElement])?.first,
       AXUIElementCopyAttributeValue(window, kAXCloseButtonAttribute as CFString, &button) == .success,
       let close = button, AXUIElementPerformAction(close as! AXUIElement, kAXPressAction as CFString) == .success {
        print("Pressed the window close button")
    } else {
        // Some runner images deny Accessibility. Send a normal Quit event, never a signal.
        print("::warning::Window close unavailable. Testing application Quit only")
        guard NSRunningApplication(processIdentifier: pid)?.terminate() == true else { exit(1) }
    }
} else {
    let list = CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID) as! [[String: Any]]
    for w in list where w[kCGWindowOwnerPID as String] as? pid_t == pid {
        let bounds = w[kCGWindowBounds as String] as! [String: Any]
        if let width = bounds["Width"] as? Int, let height = bounds["Height"] as? Int,
           width >= 800 && height >= 500 {
            print(w[kCGWindowNumber as String] as! Int)
            exit(0)
        }
    }
    exit(1)
}
SWIFT
swiftc window.swift -o window

check_stopped() {
    local name
    for name in neroshop neroshopd tor; do
        if pgrep -x "$name" >/dev/null; then
            return 1
        elif [[ $? != 1 ]]; then
            echo "pgrep failed for $name" >&2
            exit 1
        fi
    done
}

check_stopped || { echo "Unexpected process before launch"; exit 1; }
for mode in normal early; do
    log=$out/$mode.log
    (cd / && exec env -i HOME="$HOME" USER="$USER" TMPDIR="$TMPDIR" PATH="$PATH" \
        /usr/bin/sandbox-exec -f "$RUNNER_TEMP/loopback.sb" "$bin/neroshop") > "$log" 2>&1 &
    gui=$!
    for attempt in {1..60}; do
        kill -0 "$gui"
        if window=$(./window "$gui" id) && daemon=$(pgrep -P "$gui" -x neroshopd) && tor=$(pgrep -P "$daemon" -x tor); then
            break
        fi
        sleep 1
    done
    echo "$mode: window ${window:?no visible window}, GUI $gui, daemon ${daemon:?no daemon}, Tor ${tor:?no Tor}"
    if [[ $mode == normal ]]; then
        sleep 30
        kill -0 "$gui" "$daemon" "$tor"
        lsof -nP -a -p "$gui,$daemon,$tor" -d txt -Fn > "$out/loaded.txt"
        # Match by file identity. lsof can escape non-ASCII paths in its text output.
        lsof -nP -a -p "$gui" "$bin/neroshop"
        lsof -nP -a -p "$daemon" "$bin/neroshopd"
        lsof -nP -a -p "$tor" "$bin/tor/tor"
        lsof -nP -a -p "$gui" "$APP/Contents/PlugIns/imageformats/libqsvg.dylib"
        if grep -E '^n(/opt/homebrew|/usr/local)/' "$out/loaded.txt"; then exit 1; fi
        lsof -nP -a -p "$gui" -iTCP -sTCP:ESTABLISHED | grep -F -- '->127.0.0.1:50880'
        /usr/bin/python3 - <<'PY'
import socket
q = b'\x0a\x031.0\x12\x04ping\x22\x02s3'
with socket.create_connection(('127.0.0.1', 50880), 5) as s:
    s.sendall(b'\x0a' + bytes([len(q)]) + q)
    reply = s.recv(4096)
    assert b's3' in reply, reply
    print("ping reply", len(reply), "bytes")
PY
    fi
    window=$(./window "$gui" id)
    screencapture -x -o -l "$window" "$out/$mode.png"
    test -s "$out/$mode.png"
    ./window "$gui" close
    for attempt in {1..45}; do
        if check_stopped; then break; fi
        sleep 1
    done
    if ! check_stopped; then
        echo "::error::Processes still running after close"
        pgrep -lf 'neroshop|/tor/tor' | tee "$out/leftovers.txt"
        exit 1
    fi
    wait "$gui"
    echo "$mode: no leftover processes"
    if grep -F 'Unsupported image format' "$log"; then exit 1; fi
    echo "$mode: no unsupported image formats"
    unset window daemon tor
done
