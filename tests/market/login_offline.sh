#!/bin/sh
# Run from the repository root. Set OPENSSL_ROOT_DIR for non-system OpenSSL.
set -eu
tests=$(dirname "$0")
build=$(mktemp -d ./login-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
set -- -std=c++17 -Isrc -DFMT_HEADER_ONLY -isystem external/fmt/include \
       -isystem external/json/single_include -isystem external/stduuid/include -isystem external/stduuid
"${CXX:-c++}" "$@" "$tests/login_registration.cpp" -o "$build/login_registration"
"$build/login_registration"
"${CXX:-c++}" "$@" -pthread -include netinet/in.h "$tests/loader_submit.cpp" \
    src/gui/value_loader.cpp -o "$build/loader_submit"
"$build/loader_submit"
"${CXX:-c++}" "$@" -pthread -include "$tests/login_client.hpp" "$tests/login_cart.cpp" \
    src/core/market/cart.cpp src/core/database/sqlite3/sqlite3.cpp -lsqlite3 -o "$build/login_cart"
"$build/login_cart"

if [ -n "${OPENSSL_ROOT_DIR:-}" ]; then
    set -- "$@" -isystem "$OPENSSL_ROOT_DIR/include" -L"$OPENSSL_ROOT_DIR/lib"
fi
"${CXX:-c++}" "$@" "$tests/login_keys.cpp" src/core/crypto/rsa.cpp -lcrypto -o "$build/login_keys"
(cd "$build" && ./login_keys)
