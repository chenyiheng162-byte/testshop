#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
build=$(mktemp -d ./seller-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
node tests/market/seller_profile.cjs
"${CXX:-c++}" -std=c++17 -Isrc tests/market/seller_keys.cpp -lsqlite3 -o "$build/seller_keys"
"$build/seller_keys" "$build/mappings.sqlite3"
