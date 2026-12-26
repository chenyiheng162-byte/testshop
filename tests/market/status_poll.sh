#!/bin/sh
# Run the actual timer dispatch with a paused queue instead of the daemon.
set -eu
cd "$(dirname "$0")/../.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
python3 -I -S - "$build" <<'PY'
import pathlib, sys
qml = pathlib.Path('qml/main.qml').read_text()
assert 'Backend.getNetworkStatus()' not in qml, "synchronous status check on the GUI timer"
assert 'Backend.requestNetworkStatus()' in qml and 'onNetworkStatusReady' in qml
src = pathlib.Path('src/gui/backend.cpp').read_text()
start = src.index('void neroshop::Backend::requestNetworkStatus()')
pathlib.Path(sys.argv[1], 'dispatch.inc').write_text(src[start:src.index('\n}', start) + 2])
PY
"${CXX:-c++}" -std=c++17 -I"$build" tests/market/status_poll.cpp -o "$build/poll"
"$build/poll"
