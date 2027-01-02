"""Exercise the window title and notice with Qt Quick, without opening a wallet."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtQml import QQmlApplicationEngine

app = QGuiApplication([])
source = (Path(__file__).resolve().parents[1] / "qml/main.qml").read_text()
# Keep the production window chrome. Simulate the navigation header below it.
chrome = source[source.index("ApplicationWindow {"):source.index("    header:")]
chrome = chrome.replace("NeroshopComponents.Style.", "paletteStub.")
window = """
import QtQuick 2.12
import QtQuick.Controls 2.12
""" + chrome + """
    property string neroshopVersion: "1.0"
    property string network: "stagenet"
    property bool loggedIn: false
    property QtObject colors: QtObject {
        id: paletteStub
        function getColorsFromTheme() { return ["white"] }
        property color warningBgColor: "yellow"
        property color warningTextColor: "black"
    }
    header: Rectangle { height: 80; visible: mainWindow.loggedIn }
    readonly property real topInset: height - contentItem.height
    readonly property bool noticeShown: menuBar !== null && menuBar.visible
    readonly property string warning: noticeShown ? menuBar.children[0].text : ""
    readonly property bool fits: noticeShown && menuBar.children[0].paintedWidth <= menuBar.width
                                  && menuBar.children[0].paintedHeight <= menuBar.height
}
"""
engine = QQmlApplicationEngine()
engine.loadData(window.replace("Wallet.getNetworkTypeString()", "mainWindow.network").encode(),
                QUrl("file:///notice.qml"))
root, = engine.rootObjects()
root.resize(1024, 600)
for network in ("stagenet", "mainnet", "testnet"):
    root.setProperty("network", network)
    for logged in (False, True):
        root.setProperty("loggedIn", logged)
        app.processEvents()
        enabled = network == "stagenet"
        assert root.property("noticeShown") == enabled, (network, logged)
        assert ("Stagenet" in root.title()) == enabled
        extra = root.property("topInset") - (80 if logged else 0)
        if enabled:
            assert extra > 0 and root.property("fits")
            for term in ("Stagenet alpha", "test coins only"):
                assert term in root.property("warning")
        else:
            assert extra == 0
        print(network, "signed in" if logged else "entry", "notice height", extra)
root.close()
