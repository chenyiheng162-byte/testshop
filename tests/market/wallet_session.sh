#!/bin/sh
# Exercise the connection dispatch itself with a paused queue and fake listener.
set -eu
cd "$(dirname "$0")/../.."
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
python3 -I -S - "$build" <<'PY'
import pathlib, sys
cpp = pathlib.Path('src/gui/wallet_manager.cpp').read_text()
i = cpp.index('void WalletManager::connectWallet(')
pathlib.Path(sys.argv[1], 'connect.inc').write_text(cpp[i:cpp.index('\n}',i)+2])
PY
"${CXX:-c++}" -std=c++17 -I"$build" tests/market/wallet_session.cpp -o "$build/wallet_session"
"$build/wallet_session"
