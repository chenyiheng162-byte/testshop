#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
testdir=$(mktemp -d)
trap 'rm -rf "$testdir"' EXIT
"${CXX:-c++}" -std=c++17 -pthread -include netinet/in.h -Isrc -DFMT_HEADER_ONLY \
    -isystem external/fmt/include tests/market/fresh_values.cpp -o "$testdir/fresh_values"
"$testdir/fresh_values"
