#!/bin/sh
# Compile the actual GUI methods with a deterministic queue and no Qt, wallet or daemon.
set -eu
build=$(mktemp -d "${TMPDIR:-.}/inventory-test.XXXXXXXX")
trap 'rm -rf "$build"' EXIT
here=$(cd "$(dirname "$0")" && pwd)
python3 -I -S - "$build" <<'PY'
import pathlib, sys
source = pathlib.Path("src/gui/user_manager.cpp").read_text()
if "void neroshop::UserManager::nextInventoryEdit" in source:
    assert "client->put(key, *value, bytes)" in source, "stock changes must use a supported daemon method"
    client = pathlib.Path("src/core/protocol/transport/client.cpp").read_text()
    assert 'request("put"' in client.split("void Client::put(", 1)[1].split("\n}", 1)[0]
    rpc = pathlib.Path("src/core/protocol/rpc/protobuf.cpp").read_text()
    assert 'method == "put"' in rpc and "node.store(key, value)" in rpc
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
