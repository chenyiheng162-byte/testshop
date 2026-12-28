#!/usr/bin/env bash
# Build the observer in a separate job. Ship just one plugin, never a Qt runtime.
set -euo pipefail
out=${1:?usage: build.sh DESTINATION}
mkdir -p "$out/generic"
out=$(cd "$out" && pwd)
cd "$(dirname "$0")"
case "${MSYSTEM:-}" in
    UCRT64) file=cross.dll ;;
    '') file=libcross.so ;;
    *) echo "Use the UCRT64 shell on Windows" >&2; exit 1 ;;
esac
modules=(Qt5Quick Qt5Qml Qt5Widgets Qt5Network)
flags=$(pkg-config --cflags "${modules[@]}")
libs=$(pkg-config --libs "${modules[@]}")
moc=$(pkg-config --variable=host_bins Qt5Core)/moc
if [[ ! -x $moc ]]; then moc=$(command -v moc-qt5 || command -v moc); fi
# shellcheck disable=SC2086
"$moc" $flags cross.cpp -o "$out/cross.moc"
# shellcheck disable=SC2086
g++ -std=c++17 -O2 -fPIC -shared -DQT_NO_DEBUG -I"$out" $flags cross.cpp -o "$out/generic/$file" $libs
