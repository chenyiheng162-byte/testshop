#!/bin/sh
# Exercise the actual UserManager control flow with a manually drained queue.
# No Qt, daemon, wallet or wall-clock timeouts are needed.
set -eu
build=$(mktemp -d ./inventory-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
python3 -I -S - "$build" <<'PY'
import pathlib, sys
source = pathlib.Path("src/gui/user_manager.cpp").read_text()
methods = []
for method in ("delistProduct", "delistProducts", "setStockQuantity", "editInventory", "editNextInventoryItem"):
    start = source.index("void neroshop::UserManager::" + method + "(")
    methods.append(source[start:source.index("\n}", start) + 2])
pathlib.Path(sys.argv[1], "inventory_methods.inc").write_text("\n".join(methods) + "\n")
PY
nice -n 15 "${CXX:-c++}" -std=c++17 -Isrc -I"$build" -isystem external/json/single_include \
    tests/market/inventory_edit_ui.cpp -o "$build/test"
nice -n 15 "$build/test"
