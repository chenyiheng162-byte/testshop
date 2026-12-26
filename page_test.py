#!/usr/bin/env python3
"""page_test.py <repo checkout> <old|new>  Loads the real WalletPage.qml with stand-in context objects."""
import os, sys, pathlib
from PyQt5.QtCore import QObject, QUrl, QElapsedTimer, QPoint, QPointF, Qt, QVariant, pyqtProperty, pyqtSignal, pyqtSlot, QEventLoop, QTimer
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtQml import qmlRegisterSingletonType
from PyQt5.QtQuick import QQuickView, QQuickItem
from PyQt5.QtTest import QTest

repo, mode = pathlib.Path(sys.argv[1]).resolve(), sys.argv[2]
here = pathlib.Path(__file__).resolve().parent

def rows(n):
    return [{"amount": 0.5, "account_index": 0, "is_incoming": True, "is_outgoing": False,
             "tx_id": "%064x" % i, "hash": "%064x" % i} for i in range(n)]

class Wallet(QObject):
    openedChanged = pyqtSignal(); transfersChanged = pyqtSignal(); balanceChanged = pyqtSignal()
    def __init__(self):
        super().__init__(); self.data = []; self.refreshes = 0
    opened = pyqtProperty(bool, lambda s: True, notify=openedChanged)
    balanceUnlocked = pyqtProperty(float, lambda s: 1.0, notify=balanceChanged)
    balanceLocked = pyqtProperty(float, lambda s: 1.0, notify=balanceChanged)
    transfers = pyqtProperty("QVariantList", lambda s: s.data, notify=transfersChanged)
    @pyqtSlot()
    def refreshTransfers(self): self.refreshes += 1
    @pyqtSlot(result=str)
    def getPrimaryAddress(self): return "4" * 95
    @pyqtSlot(result=str)
    def getNetworkTypeString(self): return "mainnet"
    @pyqtSlot(result=int)
    def getWalletType(self): return 0
    @pyqtSlot(result=bool)
    def isSynced(self): return True
    @pyqtSlot(result=float)
    def getBalanceUnlocked(self): return 1.0

class Backend(QObject):
    @pyqtSlot(str, result=str)
    def getCurrencySign(self, c): return "$"

class Obj(QObject):
    c = pyqtSignal()
    balanceDisplay = pyqtProperty(int, lambda s: 0, notify=c)
    balanceAmountPrecision = pyqtProperty(int, lambda s: 12, notify=c)
    showCurrencySign = pyqtProperty(bool, lambda s: True, notify=c)
    requirePasswordOnWithdrawal = pyqtProperty(bool, lambda s: False, notify=c)
    blockExplorer = pyqtProperty(str, lambda s: "xmrchain.net", notify=c)
    currency = pyqtProperty(str, lambda s: "usd", notify=c)

app = QGuiApplication(sys.argv)
qmlRegisterSingletonType(QUrl.fromLocalFile(str(here / "Rates.qml")), "neroshop.CurrencyExchangeRates", 1, 0, "CurrencyExchangeRates")
view = QQuickView()
view.engine().addImportPath(str(repo / "assets/fonts"))
messages = []
view.engine().warnings.connect(lambda w: messages.extend(e.toString() for e in w))
wallet, backend, settings, price = Wallet(), Backend(), Obj(), Obj()
ctx = view.rootContext()
for name, obj in (("Wallet", wallet), ("Backend", backend), ("settingsDialog", settings), ("priceDisplayText", price)):
    ctx.setContextProperty(name, obj)
ctx.setContextProperty("pageUrl", QUrl.fromLocalFile(str(repo / "qml/pages/subpages/WalletPage.qml")))
view.setResizeMode(QQuickView.SizeRootObjectToView)
view.resize(1200, 900)
view.setSource(QUrl.fromLocalFile(str(here / "Host.qml")))
view.show()
root = view.rootObject()

def spin(ms=50):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec_()

def walk(item):
    yield item
    for c in item.childItems():
        yield from walk(c)

def cls(o): return o.metaObject().className()
def find_list():
    return next(i for i in walk(view.contentItem()) if cls(i).startswith("QQuickListView"))
def delegates(lv):
    return [c for c in lv.property("contentItem").childItems() if c.height() >= 75]
def scroller(lv):  # before the change an outer Flickable scrolled, after it the ListView does
    return lv if mode == "new" else lv.parentItem().parentItem()

spin(200)
bad = 0
def check(name, ok):
    global bad
    print("CHECK", mode, name, "ok" if ok else "FAIL"); bad += not ok

for n in (0, 3, 2000, 22000):
    wallet.data = rows(n); wallet.refreshes = 0
    t = QElapsedTimer(); t.start()
    root.metaObject()
    root.setProperty("open", True); app.processEvents(); view.grabWindow()
    ms = t.elapsed()
    spin(200)
    lv = find_list()
    print("RESULT %s open n=%d ms=%d rows_created=%d count=%d refreshes=%d" % (mode, n, ms, len(delegates(lv)), lv.property("count"), wallet.refreshes))
    t.restart()
    wallet.data = rows(n + 1); wallet.transfersChanged.emit(); app.processEvents(); view.grabWindow()
    print("RESULT %s update n=%d ms=%d rows_created=%d" % (mode, n, t.elapsed(), len(delegates(find_list()))))
    check("count follows list n=%d" % n, find_list().property("count") == n + 1)
    if n == 2000:
        lv = find_list(); s = scroller(lv)
        def click_chevron():
            d = min((d for d in delegates(lv) if d.mapToScene(QPointF(0, 0)).y() >= s.mapToScene(QPointF(0, 0)).y() - 1),
                    key=lambda d: d.y())
            area = [i for i in walk(d) if cls(i).startswith("QQuickMouseArea") and i.parentItem() and cls(i.parentItem()).startswith("QQuickText")][-1]
            p = area.mapToScene(QPointF(area.width() / 2, area.height() / 2)).toPoint()
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, p); spin(100)
            return d
        d = click_chevron()
        check("details open on click", d.height() == 300)
        click_chevron(); check("details close on click", d.height() == 75)
        click_chevron()
        s.setProperty("contentY", s.property("contentY") + 50000.0); spin(200)
        y = s.property("contentY")
        wallet.data = rows(n + 2); wallet.transfersChanged.emit(); spin(200)
        print("RESULT %s scroll before=%.0f after_update=%.0f" % (mode, y, s.property("contentY")))
        check("scroll position kept on update", abs(s.property("contentY") - y) < 2)
        s.setProperty("contentY", s.property("originY")); spin(200)
        first = min(delegates(lv), key=lambda d: d.y())
        check("opened row still open after scrolling away", first.height() == (300 if mode == "new" else 75))
        s.setProperty("contentY", s.property("originY") + s.property("contentHeight") - s.height()); spin(300)
        last = max(delegates(lv), key=lambda d: d.y())
        check("last row reachable", last.mapToScene(QPointF(0, last.height())).y() <= s.mapToScene(QPointF(0, s.height())).y() + 8)
        wallet.data = []; wallet.transfersChanged.emit(); spin(100)
        check("cleared list is empty at the top", lv.property("count") == 0 and s.property("contentY") <= 0)
    root.setProperty("open", False); spin(300)

for m in sorted(set(messages)):
    if "WalletPage" in m: print("QML", mode, m[-200:])
print("DONE", mode, "failures", bad)
sys.stdout.flush()
os._exit(1 if bad and mode == "new" else 0)
