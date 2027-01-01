"""Offline Qt 5 regression for the profile's Message seller dialog (requires PyQt5)."""
import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PyQt5.QtCore import QObject, QPointF, Qt, QUrl, pyqtSlot
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtQml import QQmlComponent
from PyQt5.QtQuick import QQuickView
from PyQt5.QtTest import QTest


class Sender(QObject):
    def __init__(self):
        super().__init__()
        self.calls = []

    @pyqtSlot(str, str, str)
    def sendMessage(self, recipient, text, key):
        self.calls.append((recipient, text, key))


source = (Path(__file__).resolve().parents[1] / "qml/pages/ProfilePage.qml").read_text()
dialog = source.split("// Message dialog", 1)[1].split("// Back button", 1)[0]
app = QGuiApplication(sys.argv)
view = QQuickView()
sender = Sender()
view.rootContext().setContextProperty("User", sender)
view.rootContext().setContextProperty("FontAwesome", {"xmark": "X", "fontFamily": ""})
component = QQmlComponent(view.engine())
component.setData(('''
import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
Item {
    width: 1024
    height: 600
    property var userModel: ({monero_address: "seller", public_key: "public"})
    Component.onCompleted: {
        messageTextArea.objectName = "editor"
        characterCountLabel.objectName = "counter"
        standardButtonsRow.objectName = "buttons"
    }
    property alias shown: messageDialog.visible
''' + dialog + '}').encode(), QUrl())
if component.isError():
    sys.exit(component.errorString())
root = component.create()
view.setContent(QUrl(), component, root)
view.show()
editor = root.findChild(QObject, "editor")
counter = root.findChild(QObject, "counter")
cancel, send = root.findChild(QObject, "buttons").childItems()
assert send.property("text") == "Send"


def click(button):
    center = QPointF(button.width() / 2, button.height() / 2)
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, button.mapToScene(center).toPoint())
    QTest.qWait(25)


failures = []
for name, draft, corrected in [
    ("ascii", "x" * 471, "x" * 470),
    ("cjk", "茶" * 157, "茶" * 156 + "!?"),
    ("emoji", "🍵" * 117 + "%\nx", "🍵" * 117 + "%\n"),
]:
    assert len(draft.encode()) == 471 and len(corrected.encode()) == 470
    root.setProperty("shown", True)
    QTest.qWait(100)
    editor.setProperty("text", draft)
    QTest.qWait(25)
    label = counter.property("text")
    disabled = not send.isEnabled()
    click(send)
    kept = root.property("shown") and editor.property("text") == draft
    print(name, label, "disabled", disabled, "kept", kept, "send calls", len(sender.calls))
    if not (disabled and kept and not sender.calls and "471 / 470" in label):
        failures.append(name)
        sender.calls.clear()
        continue
    editor.setProperty("text", corrected)
    QTest.qWait(25)
    assert "470 / 470" in counter.property("text")
    click(send)
    assert sender.calls == [("seller", corrected, "public")]
    assert not root.property("shown") and not editor.property("text")
    sender.calls.clear()
    print(name, "470 bytes sent once")
if failures:
    sys.exit("Oversized draft not protected: " + ", ".join(failures))
root.setProperty("shown", True)
QTest.qWait(100)
assert not send.isEnabled()
editor.setProperty("text", "茶" * 157)
QTest.qWait(25)
assert not send.isEnabled()
click(cancel)
assert not root.property("shown") and not editor.property("text") and not sender.calls
print("empty and cancel passed")
