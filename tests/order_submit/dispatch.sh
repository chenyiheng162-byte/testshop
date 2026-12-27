#!/bin/sh
# From the source root. No network or Qt required.
set -eu
ulimit -c 0
dir=$(mktemp -d ./dispatch-test.XXXXXXXX)
trap 'rm -rf "$dir"' EXIT
sed -n '/^\(Q_INVOKABLE \)\{0,1\}void neroshop::UserManager::createOrder(/,/^}/p' src/gui/user_manager.cpp > "$dir/dispatch.inc"
"${CXX:-c++}" -std=c++17 -I"$dir" tests/order_submit/dispatch.cpp -lsqlite3 -o "$dir/check"
TMPDIR="$dir" "$dir/check"
