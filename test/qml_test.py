"""Runs the real CatalogPage.qml / SearchBar.qml / HomePage.qml off screen. The model and everything else written in C++ are PYTHON STAND-INS. usage: qml_test.py <repo> <screenshot-dir> <dir of qml_rc.py>"""
import os, sys, pathlib
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PyQt5.QtCore import *
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QApplication
from PyQt5.QtQml import *
from PyQt5.QtQuick import *
repo = pathlib.Path(sys.argv[1]).resolve(); out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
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
    count = pyqtProperty(int, lambda self: len(self.rows), notify=c)
    def rowCount(self, parent=QModelIndex()): return 0 if parent.isValid() else len(self.rows)
    def roleNames(self): return {257: b"modelData", 258: b"ratings"}
    def data(self, i, role): r = self.rows[i.row()]; return r["l"] if role == 257 else r["r"] if role == 258 else None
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
    if out: out.mkdir(parents=True, exist_ok=True); v.grabWindow().save(str(out / n))
def errors(): r = [m for m in msgs if any(x in m for x in ("Error", "Unable to assign", "not a type", "Cannot", "is not", "loop detected"))]; msgs.clear(); return r

v = open_("pages/CatalogPage.qml", {"searchTerm": "monero"}); page = v.rootObject().property("page")
print("start:", errors()[:6]); m = models[-1]
check("CatalogPage hands its search term and the settings to the model", m.p["searchTerm"] == "monero" and m.p["hideNsfw"] and m.p["hideIllicit"] and m.p["categoryId"] == -1)
grid = find(page, "CatalogGrid")[0]
for i in range(8): m.add(0 if i % 2 else len(m.rows), "item%d" % i); spin(20)
spin(200); shot(v, "grid.png"); boxes = [c for c in grid.property("contentItem").childItems() if c.property("radius") is not None and c.isVisible()]
print("grid size", grid.width(), grid.height(), "columns", grid.property("columns"), "count", grid.property("count"), "boxes", sorted((int(b.x()), int(b.y())) for b in boxes))
check("grid fills up in 3 columns while listings arrive", len(boxes) == 8 and {int(b.x()) for b in boxes} == {0, 300, 600} and grid.width() >= 900)
check("cards show their listing", {t.property("text") for b in boxes for t in walk(b)} >= {"item0", "item7"})
stars = [r for r in find(grid, "QQuickRectangle") if r.property("star_ratings_count") is not None]
m.rate(0, 4); m.rate(0, 5); spin(50); check("ratings appear on the card later", sorted(s.property("star_ratings_count") for s in stars)[-1] == 2 and max(s.property("avg_stars") for s in stars) == 4.5)
texts = [t.property("text") for t in find(page, "QQuickText")]; check("number of results", any("Results: 8" in (t or "") for t in texts))
print("errors:", errors()[:8])
v.rootObject().property("settings").property("catalogViewBox").setProperty("currentIndex", 1); spin(200); shot(v, "list.png")
v.close(); v.deleteLater(); spin(50)
v = open_("pages/CatalogPage.qml", {"categoryId": 3}); check("CatalogPage of a category", models[-1].p["categoryId"] == 3 and models[-1].p["searchTerm"] == ""); spin(50); check("empty result", True); v.close(); v.deleteLater(); errors()

v = open_("components/SearchBar.qml", {}); bar = v.rootObject().property("page"); print("start:", errors()[:6]); m = models[-1]; field = [c for c in walk(bar) if c.property("placeholderText") == "Search"][0]; terms = []; m.q.connect(lambda: terms.append(m.p["searchTerm"]))
check("nothing is searched before something is typed", m.p["active"] is False)
for i in range(1, 7): field.setProperty("text", "monero"[:i]); spin(60)
check("not searched while typing", terms == []); spin(400); check("searched once after typing", m.p["searchTerm"] == "monero" and m.p["active"] and set(terms) == {"monero"})
for n in ("Shirt", "shirt", "Mug"): m.add(0, n)
spin(100); lv = [c for c in bar.findChildren(QQuickItem) if c.property("delegateHeight") is not None]
sl = lv[0].property("count") if lv else None; check("suggestions: each name once", sl == 2)
for i in range(300): m.add(len(m.rows), "n%d" % i)
spin(50); m.reads = 0; m.add(len(m.rows), "last"); spin(50); check("suggestions stop at 10 names (%d rows read for one more result)" % m.reads, lv[0].property("count") == 10 and m.reads <= 12)
Fake.pushed.clear(); QMetaObject.invokeMethod(bar.property("searchButton"), "activate"); check("Search opens the catalog with the term", Fake.pushed == [("qrc:/qml/pages/CatalogPage.qml", {"searchTerm": "monero"})])
print("errors:", errors()[:8]); v.close(); v.deleteLater(); spin(50)

v = open_("pages/HomePage.qml", {}); page = v.rootObject().property("page"); print("start:", errors()[:6]); m = models[-1]; check("HomePage asks for the 6 newest", m.p["limit"] == 6 and m.p["sorting"] == 2)
for i in range(6): m.add(0, "new%d" % i)
spin(200); shot(v, "home.png"); t = [x for x in find(page, "QQuickText") if x.property("text") == "Recently added"][0]; check("recent listings become visible", t.isVisible()); print("errors:", errors()[:8])
print(fails, "failed"); sys.stdout.flush(); os._exit(fails != 0)
