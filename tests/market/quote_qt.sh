#!/bin/sh
# Run from the source root with Qt 5.15 development files, no display or daemon.
set -eu
build=$(mktemp -d ./quote-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
flags=$(pkg-config --cflags Qt5Network)
libs=$(pkg-config --libs Qt5Network)
nice -n 15 "${CXX:-c++}" -std=c++17 -fPIC -Isrc $flags tests/market/quote_qt.cpp -o "$build/quote" $libs
nice -n 15 timeout 15s "$build/quote"
