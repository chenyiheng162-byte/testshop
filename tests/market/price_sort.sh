#!/bin/sh
# Exercise the model's sorting methods with an offline rate provider.
set -eu
build=$(mktemp -d ./sort-test.XXXXXXXX)
trap 'rm -f "$build/sort.inc" "$build/price_sort" "$build/xcrun_db"; rmdir "$build"' EXIT
export TMPDIR="$PWD/$build"
python3 -I -S - "$build" <<'PY'
from pathlib import Path
import sys
source = Path('src/gui/listings_model.cpp').read_text()
methods = []
for method in ['bool ListingsModel::sortsByPrice(', 'void ListingsModel::updatePrice(', 'void ListingsModel::insertRow(', 'void ListingsModel::sort(', 'bool ListingsModel::isBefore(']:
    if method not in source and ('sortsByPrice' in method or 'updatePrice' in method):
        continue  # Allows running the regression against the old comparator.
    start = source.index(method)
    methods.append(source[start:source.index('\n}', start)+2])
Path(sys.argv[1], 'sort.inc').write_text('\n'.join(methods))
PY
"${CXX:-clang++}" -std=c++17 -O1 -I"$build" tests/market/price_sort.cpp -o "$build/price_sort"
"$build/price_sort"
