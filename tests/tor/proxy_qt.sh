#!/bin/sh
# Qt 5 development packages and moc. No daemon or Tor executable required.
set -eu
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export XDG_CACHE_HOME="$work/cache" HOME="$work"
modules="Qt5Core Qt5Network Qt5Qml Qt5Concurrent Qt5Widgets"
pkg-config --exists --print-errors $modules
"${CXX:-c++}" -std=c++17 -fPIC -pthread -DNEROSHOP_USE_QT -Isrc $(pkg-config --cflags $modules) \
    -fsyntax-only src/core/price_api/*/*.cpp src/gui/currency_rate_provider.cpp src/gui/daemon_manager.cpp
"${MOC:-moc}" src/gui/proxy_manager.hpp -o "$work/moc_proxy.cpp"
"${CXX:-c++}" -std=c++17 -fPIC -pthread -DNEROSHOP_USE_QT -Isrc -Iexternal/subprocess.h $(pkg-config --cflags $modules) \
    src/core/network/tor_manager.cpp src/core/network/tor_ports.cpp \
    tests/tor/proxy_qt.cpp src/gui/proxy_manager.cpp "$work/moc_proxy.cpp" \
    $(pkg-config --libs $modules) -o "$work/proxy_qt"
"$work/proxy_qt"
