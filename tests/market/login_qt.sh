#!/bin/sh
# Instantiate the account Connections block without loading a wallet or a GUI.
. tests/market/qt_test.sh
python3 -I -S - "$build" <<'PY'
from pathlib import Path
import re
import sys

build = Path(sys.argv[1])
page = Path("qml/pages/MainPage.qml").read_text()
header = Path("src/gui/backend.hpp").read_text()
block = next((m.group(0).strip() for m in re.finditer(
    r"^([ \t]*)Connections\s*\{.*?^\1\}", page, flags=re.M | re.S)
    if "onFileLoginFinished" in m.group(0)), None)
if not block:
    raise SystemExit("No login completion handlers in MainPage")
(build / "connections.inc").write_text('R"QML(' + block + ')QML"')
signals = []
for name in ["fileLoginFinished", "seedLoginFinished", "registrationFinished",
             "generationFinished", "walletSyncStarted"]:
    match = re.search(r"\bvoid\s+" + name + r"\s*\([^;]*\)\s*;", header)
    if not match:
        raise SystemExit("Missing Backend signal " + name)
    signals.append(match.group(0))
(build / "account.hpp").write_text(
    '#include <QObject>\n#include <QVariant>\nclass Account : public QObject {\n'
    '    Q_OBJECT\nsignals:\n    ' + '\n    '.join(signals) + '\n};\n')
PY
qt_moc "$build/account.hpp" -o "$build/moc_account.cpp"
qt_run login_qt "$build/moc_account.cpp"
