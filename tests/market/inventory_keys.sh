#!/bin/sh
set -eu
build=$(mktemp -d ./inventory-keys.XXXXXXXX)
trap 'rm -f "$build/inventory_keys" "$build"/index.db* "$build/xcrun_db"; rmdir "$build"' EXIT
export TMPDIR="$PWD/$build"
nice -n 15 "${CXX:-c++}" -std=c++17 -Isrc tests/market/inventory_keys.cpp -lsqlite3 -o "$build/inventory_keys"
nice -n 15 "$build/inventory_keys" "$build/index.db"
