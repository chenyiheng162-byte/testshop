#!/bin/sh
# Run from the repository root. No Qt, daemon, wallet or network required.
set -eu
build=$(mktemp -d ./orders-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
"${CXX:-c++}" -std=c++17 -O1 -Isrc -isystem external/json/single_include \
    tests/market/orders.cpp -lsqlite3 -o "$build/orders"
"$build/orders" "$build/data.sqlite3"
