#!/bin/sh
. tests/market/qt_test.sh
test -f src/gui/inventory_model.hpp || { echo "Missing asynchronous inventory model" >&2; exit 1; }
qt_moc tests/market/qt_loader.hpp -o "$build/moc_loader.cpp"
qt_moc src/gui/inventory_model.hpp -o "$build/moc_inventory.cpp"
qt_run inventory_qt "$build/moc_loader.cpp" "$build/moc_inventory.cpp"
