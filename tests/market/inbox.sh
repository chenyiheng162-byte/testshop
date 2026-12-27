#!/bin/sh
# Run from the source tree without Qt, monero-cpp, a wallet or the daemon.
set -eu
if grep -nE 'User\.getMessages\(\)|Backend\.getDisplayNameByUserId\(' qml/pages/subpages/MessagesPage.qml; then
    echo "The inbox page still calls synchronous lookups" >&2
    exit 1
fi
if grep -n 'monero_wallet_full::create_wallet' src/gui/user_manager.cpp; then
    echo "Do not create a full wallet to read each batch of messages" >&2
    exit 1
fi
build=$(mktemp -d ./inbox-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
"${CXX:-c++}" -std=c++17 -Isrc -isystem external/json/single_include \
    tests/market/inbox_failures.cpp -lsqlite3 -o "$build/inbox_failures"
"$build/inbox_failures"
