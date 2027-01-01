"""Render the real dialog from the test fixture via a QQuickWidget off screen."""
from pathlib import Path
import sys
test = Path("tests/message_size_test.py").resolve()
data = test.read_text().split("failures = []")[0]
data = data.replace("from PyQt5.QtGui import QGuiApplication","from PyQt5.QtWidgets import QApplication as QGuiApplication").replace("from PyQt5.QtQuick import QQuickView","from PyQt5.QtQuick import QQuickItem\nfrom PyQt5.QtQuickWidgets import QQuickWidget as QQuickView")
rootfile = Path(sys.argv[1]).resolve()
__file__ = str(test)
exec(compile(data, str(test), "exec"))
root.setProperty("shown", True)
QTest.qWait(200)
editor.setProperty("text", ("Could you confirm the size of this item? Please let me know before I order. " * 7)[:471])
QTest.qWait(250)
im = view.grabFramebuffer()
assert im.save(str(rootfile)) and not im.isNull()
print(im.width(),im.height(),counter.property("text"))
