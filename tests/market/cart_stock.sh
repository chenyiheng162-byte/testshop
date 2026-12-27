#!/bin/sh
# cart_stock.sh [SOURCES]: tests/market/cart_stock.cpp with the cart in SOURCES (this tree by default)
set -eu
here=$(cd "$(dirname "$0")/../.." && pwd); tree=$(cd "${1:-$here}" && pwd); build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
cp -R "$tree/src" "$build/src"; cp "$here/tests/market/cart_stock.cpp" "$build/"; mkdir -p "$build/build/pb"
protoc -I"$tree/proto" --cpp_out="$build/build/pb" "$tree/proto/message.proto"
cd "$build"
"${CXX:-g++}" -std=c++17 -w -pthread -DNEROSHOP_USE_PROTOBUF -DNEROSHOP_USE_SYSTEM_SOCKETS -DFMT_HEADER_ONLY -I. -Isrc -I"$here/external/json/single_include" -I"$here/external/json/include" \
    -I"$here/external/fmt/include" -I"$here/external/stduuid/include" -I"$here/external/stduuid" \
    cart_stock.cpp src/core/market/cart.cpp src/core/protocol/transport/client.cpp src/core/database/sqlite3/sqlite3.cpp build/pb/message.pb.cc \
    $(pkg-config --cflags --libs protobuf sqlite3) -o cart_stock
timeout 90 ./cart_stock
