#!/bin/sh
# Compile the actual GUI methods with a deterministic queue and no Qt, wallet or daemon.
set -eu
build=$(mktemp -d "${TMPDIR:-.}/inventory-test.XXXXXXXX")
trap 'rm -rf "$build"' EXIT
here=$(cd "$(dirname "$0")" && pwd)
python3 -I -S - "$build" <<'PY'
import pathlib, sys
source = pathlib.Path("src/gui/user_manager.cpp").read_text()
methods = []
for method in ("delistProduct", "delistProducts", "setStockQuantity", "editInventory", "nextInventoryEdit", "cancelInventoryEdit"):
    start = source.find("void neroshop::UserManager::" + method + "(")
    if start >= 0:
        methods.append(source[start:source.index("\n}", start) + 2])
pathlib.Path(sys.argv[1], "inventory_methods.inc").write_text("\n".join(methods) + "\n")
PY
"${CXX:-c++}" -std=c++17 -Isrc -I"$build" -isystem external/json/single_include \
    "$here/inventory_edits.cpp" -o "$build/test"
"$build/test"
