#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
"${CXX:-c++}" -std=c++17 -Isrc -DFMT_HEADER_ONLY -isystem external/fmt/include \
    -isystem external/json/single_include -isystem external/stduuid/include -isystem external/stduuid \
    -pthread -include tests/market/login_client.hpp tests/market/login_cart.cpp \
    src/core/market/cart.cpp src/core/database/sqlite3/sqlite3.cpp -lsqlite3 -o "$build/login_cart"
"$build/login_cart"
