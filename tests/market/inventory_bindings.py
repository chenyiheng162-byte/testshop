"""Run with PyQt5, from the repository root. Exercise the real table offscreen."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt5 import sip
from PyQt5.QtCore import QObject, QUrl
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtQml import QQmlComponent, QQmlEngine

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
app = QGuiApplication([])
engine = QQmlEngine()
engine.addImportPath(str(Path("assets/fonts").resolve()))
with TemporaryDirectory() as tmp:
    module = Path(tmp, "neroshop/InventoryModel")
    module.mkdir(parents=True)
    (module / "qmldir").write_text("module neroshop.InventoryModel\nInventoryModel 1.0 InventoryModel.qml\n")
    (module / "InventoryModel.qml").write_text("""
        import QtQuick 2.12
        ListModel {
            objectName: "inventory"
            property string sellerId
            property bool showOutOfStock
            property int productsCount: sellerId ? 3 : 0
            property int reloads
            function reload() { ++reloads }
        }
    """)
    engine.addImportPath(tmp)
    root = QQmlComponent(engine)
    root.setData(b"""
        import QtQuick 2.12
        Item {
            property int removals
            function delistProducts(keys) { ++removals }
            property bool logged: true
            property bool checked: true
            property string seller: "alice"
            signal inventoryChanged()
            signal userChanged()
            signal userLogged()
            function getId() { return seller }
            function getString(key) { return "DefaultDark" }
            function getBool(key) { return true }
        }
    """, QUrl())
    user = root.create()
    for name in ["User", "Settings", "showOutOfStockProductsBox"]:
        engine.rootContext().setContextProperty(name, user)

    url = QUrl.fromLocalFile(str(Path("qml/components/InventoryTable.qml").resolve()))
    component = QQmlComponent(engine, url)
    assert component.isReady(), component.errorString()
    table = component.create()
    model = table.findChild(QObject, "inventory")
    assert model.property("sellerId") == "alice"
    assert table.property("productsCount") == 3
    user.setProperty("checked", False)
    assert not model.property("showOutOfStock")
    assert model.property("reloads") == 0
    user.inventoryChanged.emit()
    assert model.property("reloads") == 1
    table.setProperty("pageVisible", False)
    assert model.property("sellerId") == ""
    user.inventoryChanged.emit()
    user.setProperty("seller", "bob")
    user.userChanged.emit()
    assert model.property("sellerId") == "" and model.property("reloads") == 1
    table.setProperty("pageVisible", True)
    assert model.property("sellerId") == "bob"
    user.setProperty("seller", "carol")
    user.userChanged.emit()
    user.userLogged.emit()
    assert model.property("sellerId") == "carol" and model.property("reloads") == 1
    user.userChanged.emit()  # new session, same account
    assert model.property("reloads") == 2
    user.setProperty("logged", False)
    user.userLogged.emit()
    assert table.property("productsCount") == 0
    table.removeSelectedItems()  # A confirmation may outlive its selection
    assert user.property("removals") == 0
    sip.delete(table)
    sip.delete(engine)
