"""Runs the real CatalogPage.qml with its PaginationBar off screen. The model and everything else written in C++ are PYTHON STAND-INS. usage: qml_test.py <repo> <screenshot-dir> <dir of qml_rc.py>"""
import os, sys, pathlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PyQt5.QtCore import *
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QApplication
from PyQt5.QtQml import *
from PyQt5.QtQuick import *
repo = pathlib.Path(sys.argv[1]).resolve(); out = pathlib.Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
sys.path.insert(0, sys.argv[3]); import qml_rc # pyrcc5 qml.qrc
app = QApplication([]); app.setApplicationName("t"); msgs = []
qInstallMessageHandler(lambda t, c, m: msgs.append(m))
fails = 0
def check(name, ok):
    global fails; print("PASS" if ok else "FAIL", name, flush=True); fails += not ok
models = []
class ListingsModel(QAbstractListModel):
    q = pyqtSignal(); a = pyqtSignal(); s = pyqtSignal(); c = pyqtSignal()
    def __init__(self, parent=None): super().__init__(parent); self.p = dict(active=True, searchTerm="", categoryId=-1, hideNsfw=False, hideIllicit=True, limit=-1, sorting=0); self.rows = []; self.reads = 0; models.append(self)
    def _mk(n, t, sigobj, signame):
        def g(self): return self.p[n]
        def st(self, v):
            if self.p[n] != v: self.p[n] = v; getattr(self, signame).emit()
        return pyqtProperty(t, g, st, notify=sigobj)
    active = _mk("active", bool, a, "a"); searchTerm = _mk("searchTerm", str, q, "q"); categoryId = _mk("categoryId", int, q, "q"); hideNsfw = _mk("hideNsfw", bool, q, "q"); hideIllicit = _mk("hideIllicit", bool, q, "q"); limit = _mk("limit", int, q, "q"); sorting = _mk("sorting", int, s, "s")
    pz = pyqtSignal(); pg = pyqtSignal()
    def _ps(self): return self.p.get("pageSize", 0)
    def _sps(self, v): self.beginResetModel(); self.p["pageSize"] = v; self.p["page"] = 0; self.endResetModel(); self.c.emit()
    pageSize = pyqtProperty(int, _ps, _sps, notify=pz)
    def _first(self): return self.p.get("page", 0) * self._ps()
    def _pages(self): return (len(self.rows) - 1) // self._ps() + 1 if self._ps() and self.rows else 1
    def _spg(self, v):
        v = max(0, min(v, self._pages() - 1))
        if v != self.p.get("page", 0): self.beginResetModel(); self.p["page"] = v; self.endResetModel(); self.pg.emit(); self.c.emit()
    page = pyqtProperty(int, lambda self: self.p.get("page", 0), _spg, notify=pg)
    pageCount = pyqtProperty(int, _pages, notify=c)
    total = pyqtProperty(int, lambda self: len(self.rows), notify=c)
    def rowCount(self, parent=QModelIndex()):
        if parent.isValid(): return 0
        rest = max(0, len(self.rows) - self._first())
        return min(rest, self._ps()) if self._ps() else rest
    count = pyqtProperty(int, lambda self: self.rowCount(), notify=c)
    def fill(self, n, prefix="item"): # a reset, the real model inserts row by row (tested in C++)
        self.beginResetModel(); self.rows = [dict(l=dict(key="k%s%d" % (prefix, i), listing_uuid="u%d" % i, product_name="%s%d" % (prefix, i), price=1.5, currency="XMR", product_images=[dict(name="a.jpg", id=0)], seller_id="s"), r=[]) for i in range(n)]; self.p["page"] = min(self.p.get("page", 0), self._pages() - 1); self.endResetModel(); self.pg.emit(); self.c.emit()
    def roleNames(self): return {257: b"modelData", 258: b"ratings"}
    def data(self, i, role): r = self.rows[self._first() + i.row()]; return r["l"] if role == 257 else r["r"] if role == 258 else None
    @pyqtSlot(int, result="QVariantMap")
    def get(self, i): self.reads += 1; return self.rows[i]["l"]
    def add(self, at, name, ratings=()): self.beginInsertRows(QModelIndex(), at, at); self.rows.insert(at, dict(l=dict(key="k" + name, listing_uuid="u" + name, product_name=name, price=1.5, currency="XMR", product_images=[dict(name="a.jpg", id=0)], seller_id="s"), r=list(ratings))); self.endInsertRows(); self.c.emit()
    def rate(self, i, stars): self.rows[i]["r"] = self.rows[i]["r"] + [dict(stars=stars)]; self.dataChanged.emit(self.index(i), self.index(i), [258])
class Enum(QObject): pass
class Fake(QObject):
    pushed = []
    @pyqtSlot(str, result=int)
    def getCurrencyDecimals(self, c): return 2
    @pyqtSlot(str, result=str)
    def getCurrencySign(self, c): return "$"
    @pyqtSlot("QVariant", result=float)
    def getProductAverageStars(self, r): r = r.toVariant() if isinstance(r, QJSValue) else r; return sum(x["stars"] for x in r) / len(r) if r else 0.
    @pyqtSlot("QVariant", result=int)
    def getProductStarCount(self, r): r = r.toVariant() if isinstance(r, QJSValue) else r; return len(r or [])
    @pyqtSlot(str, result=bool)
    @pyqtSlot(str, bool, result=bool)
    def getBool(self, k, d=True): return True
    @pyqtSlot(str, result=str)
    @pyqtSlot(str, str, result=str)
    def getString(self, k, d=""): return d
    @pyqtSlot(str, result=bool)
    def hasFavorited(self, k): return False
    @pyqtSlot("QVariant", result=int)
    def getCategoryProductCount(self, k): return 1
    @pyqtSlot(result="QVariantList")
    @pyqtSlot(bool, result="QVariantList")
    def getCategoryList(self, b=False): return [dict(id=3, name="Books", thumbnail="NULL", description="")]
    @pyqtSlot()
    def uncheckAllButtons(self): pass
    @pyqtSlot(str, "QVariant")
    @pyqtSlot(str, "QVariant", int)
    def pushPageWithProperties(self, url, p, op=0): Fake.pushed.append((url, p.toVariant() if isinstance(p, QJSValue) else p))

tmp = QTemporaryDir(); T = pathlib.Path(tmp.path())
(T / "Rates.qml").write_text("pragma Singleton\nimport QtQuick 2.12\nQtObject { function convertToXmr(a, c) { return a } function getXmrPrice(c) { return 200 } }")
(T / "host.qml").write_text("""import QtQuick 2.12
import QtQuick.Controls 2.12
Item { id: host; width: 1200; height: 800; property alias page: loader.item; property alias settings: settingsDialog
  QtObject { id: settingsDialog; property bool hideNsfwProducts: true; property bool hideIllicitProducts: true; property bool hideProductDetails: false; property bool gridDetailsAlignCenter: false; property int lastUsedListingSorting: 0; property var catalogPriceBox: ({currentIndex: 0}); property QtObject catalogViewBox: QtObject { property int currentIndex: 0 } }
  Loader { id: loader; width: sourcePage.indexOf("SearchBar") < 0 ? 1200 : 600; height: 800; property string sourcePage: ""; function open(p, props) { sourcePage = p; setSource("qrc:/qml/" + p, props) } }
  function open(p, props) { loader.open(p, props) } }""")
qmlRegisterType(ListingsModel, "neroshop.ListingsModel", 1, 0, "ListingsModel")
qmlRegisterSingletonType(QUrl.fromLocalFile(str(T / "Rates.qml")), "neroshop.CurrencyExchangeRates", 1, 0, "CurrencyExchangeRates")
import enum
class EnumW(QObject):
    class Sorting(enum.IntEnum): SortNone, SortByCategory, SortByMostRecent, SortByOldest, SortByAlphabeticalOrder, SortByPriceLowest, SortByPriceHighest = range(7)
    Q_ENUM(Sorting)
qmlRegisterUncreatableType(EnumW, "neroshop.Enums", 1, 0, "Enum", "")
fake = Fake()
def spin(ms): l = QEventLoop(); QTimer.singleShot(ms, l.quit); l.exec_()
def open_(page, props):
    v = QQuickView(); e = v.engine(); e.addImportPath(":/assets/fonts")
    for n in ("Backend", "User", "navBar", "pageStack", "Script", "Settings"): v.rootContext().setContextProperty(n, fake)
    v.setSource(QUrl.fromLocalFile(str(T / "host.qml"))); v.show(); models.clear()
    QMetaObject.invokeMethod(v.rootObject(), "open", Q_ARG("QVariant", page), Q_ARG("QVariant", props)); spin(200)
    if os.environ.get("V"): print("\n".join(msgs), [x.toString() for x in v.errors()])
    return v
def walk(o):
    for c in o.childItems(): yield c; yield from walk(c)
def find(o, cls): return [c for c in walk(o) if c.metaObject().className().startswith(cls)]
def shot(v, n):
    if not out: return
    out.mkdir(parents=True, exist_ok=True); r = v.rootObject().grabToImage(); assert r is not None, n
    done = QEventLoop(); r.ready.connect(done.quit); QTimer.singleShot(3000, done.quit); done.exec_()
    im = r.image(); bg = QImage(im.size(), QImage.Format_RGB32); bg.fill(QColor("#202020")); q = QPainter(bg); q.drawImage(0, 0, im); q.end(); print("shot", n, im.width(), im.height(), bg.save(str(out / n)), flush=True)
def errors(): r = [m for m in msgs if any(x in m for x in ("Error", "Unable to assign", "not a type", "Cannot", "is not", "loop detected"))]; msgs.clear(); return r

from PyQt5.QtTest import QTest
from PyQt5.QtGui import QImage, QColor, QPainter

def texts(page): return [t.property("text") or "" for t in find(page, "QQuickText")]
def names(view): # listings on the cards that exist, by the image they ask for (the list cards show no text yet)
    return {str(c.property("source").toString()).split("id=k")[1].split("&")[0] for c in walk(view.property("contentItem")) if c.metaObject().className().startswith("QQuickImage") and "id=k" in c.property("source").toString()}
def header(page): return [t for t in texts(page) if t.startswith("Page ")][0]
for index, view_name, cls in ((0, "grid", "CatalogGrid"), (1, "list", "CatalogList")):
    v = open_("pages/CatalogPage.qml", {"searchTerm": "monero"}); root = v.rootObject(); page = root.property("page"); m = models[-1]
    root.property("settings").property("catalogViewBox").setProperty("currentIndex", index); spin(100)
    view = find(page, cls)[0]; bar = find(page, "PaginationBar")[0]
    back, nxt, field = bar.property("firstButton"), bar.property("secondButton"), bar.property("numberField")
    check(view_name + ": 12 per page", m.p["pageSize"] == 12)
    check(view_name + ": empty list: page 1 of 1, no pagination bar", header(page) == "Page 1 of 1 (Results: 0)" and not bar.isVisible())
    m.fill(12); spin(150); check(view_name + ": exactly one page: no bar", header(page) == "Page 1 of 1 (Results: 12)" and not bar.isVisible())
    m.fill(30); spin(150); shot(v, view_name + "-page1.png")
    check(view_name + ": 3 pages, 12 shown", header(page) == "Page 1 of 3 (Results: 30)" and bar.isVisible() and view.property("count") == 12)
    check(view_name + ": previous is disabled on the first page", not back.property("enabled") and nxt.property("enabled"))
    top = bar.mapToScene(QPointF(0, 0)).y(); check(view_name + ": the bar is inside the window, below the listings (y=%d)" % top, top + bar.height() <= 800 and top >= view.mapToScene(QPointF(0, 0)).y() + view.height() - 1)
    def click(item):
        p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint(); QTest.mouseClick(v, Qt.LeftButton, Qt.NoModifier, p); spin(150)
    view.setProperty("contentY", 400); spin(50)
    click(nxt); check(view_name + ": mouse click on Next", m.p["page"] == 1 and field.property("text") == "2" and view.property("contentY") == view.property("originY"))
    check(view_name + ": page 2 starts with item12", "item12" in names(view) and "item0" not in names(view))
    nxt.forceActiveFocus(Qt.TabFocusReason); spin(20); QTest.keyClick(v, Qt.Key_Return); spin(150)
    check(view_name + ": Return on Next goes to the last page", m.p["page"] == 2 and view.property("count") == 6)
    check(view_name + ": on the last page Next is disabled and the focus moves to Previous", not nxt.property("enabled") and back.property("activeFocus"))
    shot(v, view_name + "-last-page.png")
    QTest.keyClick(v, Qt.Key_Space); spin(150); check(view_name + ": Space on Previous", m.p["page"] == 1)
    nxt.forceActiveFocus(Qt.TabFocusReason); spin(20); QTest.keyClick(v, Qt.Key_Tab, Qt.ShiftModifier); spin(20)
    check(view_name + ": Shift+Tab from Next reaches the page number", field.property("activeFocus"))
    def type_(s):
        field.forceActiveFocus(); spin(20); QTest.keyClick(v, Qt.Key_A, Qt.ControlModifier)
        if s:
            for ch in s: QTest.keyClick(v, ch)
        else: QTest.keyClick(v, Qt.Key_Backspace)
        QTest.keyClick(v, Qt.Key_Return); spin(150)
    type_("1"); check(view_name + ": typed page number", m.p["page"] == 0 and field.property("text") == "1")
    type_("99"); check(view_name + ": too large a number gives the last page", m.p["page"] == 2 and field.property("text") == "3")
    type_("0"); check(view_name + ": 0 gives the first page", m.p["page"] == 0 and field.property("text") == "1")
    nxt.forceActiveFocus(); click(nxt); check(view_name + ": the number follows again after typing", field.property("text") == "2")
    type_(""); check(view_name + ": empty field changes nothing", m.p["page"] == 1 and field.property("text") == "2")
    m.fill(3); spin(150); check(view_name + ": page that no longer exists", m.p["page"] == 0 and not bar.isVisible() and view.property("count") == 3)
    print("errors:", errors()[:8]); v.close(); v.deleteLater(); spin(50)
v = open_("pages/CatalogPage.qml", {"searchTerm": "x"}); page = v.rootObject().property("page"); models[-1].fill(30); spin(100)
ctx = QQmlEngine.contextForObject(page)
for obj, want in (("firstButton", "Previous page"), ("secondButton", "Next page"), ("numberField", "Page number")):
    item = find(page, "PaginationBar")[0].property(obj)
    got = QQmlProperty(item, "Accessible.name", QQmlEngine.contextForObject(item)).read()
    check("accessible name: %s (got %r)" % (want, got), got == want)
check("no QML errors", not errors())
print(fails, "failed"); sys.stdout.flush(); os._exit(fails != 0)
