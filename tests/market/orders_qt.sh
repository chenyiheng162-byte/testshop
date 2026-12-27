#!/bin/sh
. tests/market/qt_test.sh
test -f src/gui/orders_model.hpp || { echo "Missing asynchronous orders model" >&2; exit 1; }
qt_moc src/gui/orders_model.hpp -o "$build/moc_orders.cpp"
qt_run orders_qt "$build/moc_orders.cpp"
