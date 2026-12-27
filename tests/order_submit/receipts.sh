#!/bin/sh
# From the source root. The fake IPC, rates and SQLite database need no daemon.
set -eu
build=$(mktemp -d ./order-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
"${CXX:-c++}" -std=c++17 -DFMT_HEADER_ONLY -Isrc -Iexternal/stduuid/include -Iexternal/stduuid -Iexternal/lua/src \
    -isystem external/json/single_include -isystem external/fmt/include \
    -include tests/order_submit/offline_client.hpp tests/order_submit/receipts.cpp \
    src/core/market/cart.cpp src/core/market/order.cpp src/core/database/sqlite3/sqlite3.cpp \
    -lsqlite3 -o "$build/order_submit"
"$build/order_submit"
