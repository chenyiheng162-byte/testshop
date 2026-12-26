#!/bin/sh
# Isolate the real profile model from the GUI's wallet and rate-provider dependencies.
. tests/market/qt_test.sh
python3 -I -S - "$build" <<'PY'
from pathlib import Path
import re
import sys

build = Path(sys.argv[1])
header = Path('src/gui/listings_model.hpp').read_text()
source = Path('src/gui/listings_model.cpp').read_text()
if 'class SellerProfile :' not in header:
    raise SystemExit('Missing asynchronous seller profile')
start = header.index('class SellerProfile :')
declaration = header[start:header.index('\n};', start) + 3]
methods = re.findall(r'^[^\n{}();]*SellerProfile::~?\w+\(.*?^\}', source, re.M | re.S)
(build / 'profile.hpp').write_text('namespace neroshop {\n' + declaration + '\n}\n')
(build / 'profile.inc').write_text('\n'.join(methods))
PY
qt_moc tests/market/qt_loader.hpp -o "$build/moc_loader.cpp"
qt_moc -i "$build/profile.hpp" -o "$build/profile.moc"
qt_run seller_qt "$build/moc_loader.cpp"
