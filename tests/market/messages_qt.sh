#!/bin/sh
# Qt 5.15, no display or daemon required. Run from the repository root.
set -eu
build=$(mktemp -d ./messages-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
flags=$(pkg-config --cflags Qt5Test Qt5Concurrent)
libs=$(pkg-config --libs Qt5Test Qt5Concurrent)
moc=${MOC:-$(pkg-config --variable=host_bins Qt5Core)/moc}
"$moc" $flags -Isrc/gui tests/market/messages_qt.cpp -o "$build/messages_qt.moc"
"${CXX:-c++}" -std=c++17 -fPIC -I"$build" -Isrc/gui $flags tests/market/messages_qt.cpp -o "$build/messages_qt" $libs
HOME=$TMPDIR "$build/messages_qt"
