#!/bin/sh
# From the source root. Stub signing, encryption, serialization and daemon responses.
set -eu
build=$(mktemp -d ./submit-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
case "$(uname -s)" in
    Darwin) gc=-Wl,-dead_strip ;;
    *) gc=-Wl,--gc-sections ;;
esac
"${CXX:-c++}" -std=c++17 -ffunction-sections -fdata-sections "$gc" -DFMT_HEADER_ONLY \
    -Isrc -Iexternal/stduuid/include -Iexternal/stduuid -Iexternal/lua/src \
    -isystem external/json/single_include -isystem external/fmt/include \
    -isystem "${OPENSSL_INCLUDE:-/opt/homebrew/opt/openssl@3/include}" \
    -include tests/market/offline_client.hpp -include tests/market/offline_wallet.hpp \
    tests/market/submit_payload.cpp src/core/market/user.cpp src/core/market/seller.cpp \
    src/core/market/cart.cpp src/core/market/product.cpp src/core/market/listing.cpp \
    src/core/market/order.cpp -o "$build/submit_payload"
"$build/submit_payload"
