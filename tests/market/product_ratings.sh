#!/bin/sh
set -eu
node tests/market/product_ratings.cjs
build=$(mktemp -d ./ratings-test.XXXXXXXX)
trap 'rm -f "$build/ratings.inc" "$build/product_ratings" "$build/xcrun_db"; rmdir "$build"' EXIT
export TMPDIR="$PWD/$build"
python3 -I -S - "$build" <<'PY'
from pathlib import Path
import sys
source = Path('src/gui/listings_model.cpp').read_text()
methods = []
for name in ['~ProductRatings', 'cancel', 'reload', 'update', 'onLoaded']:
    start = source.index('ProductRatings::' + name + '(')
    start = source.rindex('\n', 0, start)
    methods.append(source[start:source.index('\n}', start)+2])
Path(sys.argv[1], 'ratings.inc').write_text('\n'.join(methods))
PY
clang++ -std=c++17 -O1 -I"$build" tests/market/product_ratings.cpp -o "$build/product_ratings"
"$build/product_ratings"
