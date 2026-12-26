#!/usr/bin/env python3
"""page_test.py <repo checkout> <old|new>  Loads the real WalletPage.qml with stand-in context objects."""
import os, sys, pathlib
from PyQt5.QtCore import QMetaObject, Q_ARG, Q_RETURN_ARG, QObject, QUrl, QElapsedTimer, QPoint, QPointF, Qt, QVariant, pyqtProperty, pyqtSignal, pyqtSlot, QEventLoop, QTimer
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
        def top_row():
            top = s.mapToScene(QPointF(0, 0)).y()
            for d in delegates(find_list()):
                y = d.mapToScene(QPointF(0, 0)).y()
                if y <= top + 7 and y + d.height() > top + 7:
                    ids = [i.property("text") for i in walk(d) if cls(i).startswith("QQuickText") and str(i.property("text")).startswith("Transaction ID")]
                    return int(ids[0].split()[-1], 16), round(top - y)
        for where, target in (("middle", 50000.0), ("near the start", 130.0), ("end", None)):
            if target is None: target = s.property("originY") + s.property("contentHeight") - s.height()
            if where == "near the start": s.setProperty("contentY", s.property("originY")); spin(300); target = s.property("originY") + 130.0
            s.setProperty("contentY", float(target)); spin(300)
            a = top_row()
            wallet.data = rows(n + 2); wallet.transfersChanged.emit(); spin(300)
            b = top_row()
            print("RESULT %s top row and offset, %s: before=%s after=%s" % (mode, where, a, b))
            check("same row stays on top after an update (%s)" % where, a is not None and b is not None and abs(a[0] - b[0]) <= (1 if where == "end" else 0) and (where == "end" or abs(a[1] - b[1]) <= 2))
        s.setProperty("contentY", s.property("originY")); spin(200)
        first = min(delegates(lv), key=lambda d: d.y())
        check("opened row still open after scrolling away", first.height() == (300 if mode == "new" else 75))
        s.setProperty("contentY", s.property("originY") + s.property("contentHeight") - s.height()); spin(300)
        last = max(delegates(lv), key=lambda d: d.y())
        check("last row reachable", last.mapToScene(QPointF(0, last.height())).y() <= s.mapToScene(QPointF(0, s.height())).y() + 8)
        # a self-send: two rows with one tx_id, only the opened one may come back open
        pair = rows(5); pair[1] = dict(pair[0], is_incoming=False, is_outgoing=True)
        wallet.data = pair; wallet.transfersChanged.emit(); spin(300)
        s.setProperty("contentY", s.property("originY")); spin(300)
        def row(i):  # the laid out rows only; released ones can linger among the children
            lv = find_list(); y = s.property("originY") + 1
            for _ in range(i):
                y += QMetaObject.invokeMethod(root, "rowAt", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", lv), Q_ARG("QVariant", y)).height() + 7
            return QMetaObject.invokeMethod(root, "rowAt", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", lv), Q_ARG("QVariant", y))
        def heights():
            return [int(row(0).height()), int(row(1).height())]
        def click_row(i):
            area = [a for a in walk(row(i)) if cls(a).startswith("QQuickMouseArea") and a.parentItem() and cls(a.parentItem()).startswith("QQuickText")][-1]
            QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier, area.mapToScene(QPointF(area.width() / 2, area.height() / 2)).toPoint()); spin(300)
        if mode == "new":
            if heights()[0] != 75: click_row(0)
            if heights()[1] != 75: click_row(1)
            click_row(0)
            before = heights()
            wallet.data = list(pair) + rows(6)[5:]; wallet.transfersChanged.emit(); spin(300)
            print("RESULT %s self-send pair heights before=%s after=%s" % (mode, before, heights()))
            check("only the opened row of a self-send stays open", before == [300, 75] and heights() == [300, 75])
        wallet.data = []; wallet.transfersChanged.emit(); spin(100)
        check("cleared list is empty at the top", lv.property("count") == 0 and s.property("contentY") <= 0)
    root.setProperty("open", False); spin(300)

for m in sorted(set(messages)):
    if "WalletPage" in m: print("QML", mode, m[-200:])
print("DONE", mode, "failures", bad)
sys.stdout.flush()
os._exit(1 if bad and mode == "new" else 0)
