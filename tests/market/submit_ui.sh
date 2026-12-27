#!/bin/sh
# Compile the actual dispatch and completion methods with a manually drained queue.
set -eu
build=$(mktemp -d ./submit-ui.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"
python3 -I -S - "$build" <<'PY'
import pathlib, sys
source = pathlib.Path("src/gui/user_manager.cpp").read_text()
methods = []
for name in ("bool isSubmitting", "bool needsCheck", "void checkSubmit", "void completeWrite", "bool beginSubmit", "void finishSubmit", "void createOrder", "bool sendMessage"):
    result, method = name.split()
    start = source.index(result + " neroshop::UserManager::" + method + "(")
    methods.append(source[start:source.index("\n}", start) + 2])
pathlib.Path(sys.argv[1], "dispatch.inc").write_text("\n".join(methods) + "\n")
PY
nice -n 15 "${CXX:-c++}" -std=c++17 -I"$build" tests/market/submit_ui.cpp -lsqlite3 -o "$build/test"
nice -n 15 "$build/test"
