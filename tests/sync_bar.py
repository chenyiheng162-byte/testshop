"""Check the sync bar's timer bindings with a closed, syncing and synced wallet."""
from pathlib import Path
import re

qml = (Path(__file__).resolve().parents[1] / "qml/main.qml").read_text()
bar = qml.split("id: moneroDaemonSyncBar", 1)[1].split("NeroshopComponents.Hint", 1)[0]
timer = bar.split("Timer {", 1)[1]


def binding(name):
    return re.search(r"^\s*" + name + r":\s*([^/\n]+)", timer, re.M)[1].strip()


assert binding("running") == "Wallet.opened", "closed wallets still poll"
interval = re.fullmatch(r"moneroDaemonSyncBar.value >= 1.0 \? (\d+) : (\d+)", binding("interval"))
assert interval and int(interval[1]) >= 1000 and 200 <= int(interval[2]) <= 500
assert binding("repeat") == "true" and binding("triggeredOnStart") == "true"
assert binding("onTriggered") == "moneroDaemonSyncBar.value = Wallet.getSyncPercentage()"
assert "if (!running) moneroDaemonSyncBar.value = 0" in timer
assert "visible: !settingsDialog.hideWalletSyncBarOnFull || moneroDaemonSyncBar.value < 1.0" in qml
print("Sync bar timer and visibility bindings passed")
