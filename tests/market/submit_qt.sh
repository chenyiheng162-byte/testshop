#!/bin/sh
# Test the worker queue and Qt completion dispatch without a wallet or daemon.
. tests/market/qt_test.sh
python3 -I -S - "$build" <<'PY'
from pathlib import Path
import sys

build = Path(sys.argv[1])
header = Path('src/gui/listings_model.hpp').read_text()
source = Path('src/gui/listings_model.cpp').read_text()
start = header.index('class ListingsLoader :')
declaration = header[start:header.index('\n};', start) + 3]
start = source.index('ListingsLoader::ListingsLoader(')
methods = source[start:source.index('ListingsModel::ListingsModel(', start)]
if 'ListingsLoader::submit(' not in methods:
    raise SystemExit('Expected queued submission on ListingsLoader')
(build / 'loader.hpp').write_text(
    '#pragma once\n#include <QObject>\n#include "value_loader.hpp"\n'
    'namespace neroshop {\n' + declaration + '\n}\n')
(build / 'loader.inc').write_text('namespace neroshop {\n' + methods + '\n}\n')
PY
qt_moc "$build/loader.hpp" -o "$build/moc_loader.cpp"
qt_run submit_qt "$build/moc_loader.cpp" src/gui/value_loader.cpp
