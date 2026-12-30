#!/bin/bash
# Fork only. What the window does when its own neroshopd fails. Run on a fresh Mac with no other neroshop or Tor processes.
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
line="neroshopd stopped before the window could connect to it"
# crash: exits before it listens. hang: never listens. kill: the real one, killed while it starts.
cp "$bin/neroshopd" real-neroshopd
echo 'int main(void) { sleep(2); return 3; }' > crash.c
echo 'int main(void) { for(;;) sleep(60); }' > hang.c
for mode in crash hang; do clang -include unistd.h "$mode.c" -o "$mode"; done
for mode in crash hang kill; do
    log=$out/$mode.log
    if [[ $mode == kill ]]; then cp real-neroshopd "$bin/neroshopd"; else cp "$mode" "$bin/neroshopd"; fi
    (cd / && exec env -i HOME="$HOME" USER="$USER" TMPDIR="$TMPDIR" PATH="$PATH" \
        /usr/bin/sandbox-exec -f "$RUNNER_TEMP/loopback.sb" "$bin/neroshop") > "$log" 2>&1 &
    gui=$!
    if [[ $mode == kill ]]; then
        for attempt in {1..600}; do
            if daemon=$(pgrep -P "$gui" -x neroshopd); then kill -9 "$daemon"; echo "killed $daemon"; break; fi
            sleep 0.05
        done
    fi
    for attempt in {1..60}; do
        kill -0 "$gui"
        if ./window "$gui" id >/dev/null; then break; fi
        sleep 1
    done
    ./window "$gui" id >/dev/null
    sleep 12
    kill -0 "$gui"
    count=$(grep -cF "$line" "$log" || true)
    echo "$mode: message shown $count times"
    ps -o pid,pcpu,etime,comm -p "$gui"
    if [[ $mode == hang ]]; then
        test "$count" = 0
        pgrep -P "$gui" -x neroshopd
    else
        test "$count" = 1
        if pgrep -x neroshopd; then echo "a second neroshopd was started"; exit 1; fi
    fi
    screencapture -x -o -l "$(./window "$gui" id)" "$out/$mode.png"
    start=$(/usr/bin/python3 -c 'import time; print(time.time())')
    ./window "$gui" close
    for attempt in {1..200}; do
        if ! kill -0 "$gui" 2>/dev/null; then break; fi
        sleep 0.1
    done
    /usr/bin/python3 - "$start" "$mode" <<'PY'
import sys, time
took = time.time() - float(sys.argv[1])
print(f"{sys.argv[2]}: closed after {took:.1f}s")
assert took < 5, took
PY
    pkill -x tor || true # a killed daemon cannot stop its Tor
    sleep 1
    check_stopped || { echo "::error::left over after $mode"; pgrep -lf 'neroshop|/tor/tor'; exit 1; }
    wait "$gui" || { echo "exit code $?"; exit 1; }
done
echo "all three passed"
