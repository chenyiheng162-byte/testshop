#!/bin/sh
. tests/market/qt_test.sh
test -f src/gui/messages_model.hpp || { echo "Missing asynchronous messages model" >&2; exit 1; }
qt_moc tests/market/qt_loader.hpp -o "$build/moc_loader.cpp"
qt_moc src/gui/messages_model.hpp -o "$build/moc_messages.cpp"
qt_run messages_qt "$build/moc_loader.cpp"
