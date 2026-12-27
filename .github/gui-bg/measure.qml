// The same pages and actions on gui-base and on the merged branches.
import QtQuick 2.12
import QtQuick.Controls 2.12

Driver {
    id: driver
    readonly property var made: JSON.parse(Bench.read(work + "/data.json"))
    function open(url, props) {
        if (pageStack.depth > 1) pageStack.pop(null, StackView.Immediate)
        if (props) pageStack.pushPageWithProperties(url, props, StackView.Immediate)
        else pageStack.pushPage(url, StackView.Immediate)
    }
    function shipping() { return JSON.stringify({name: "Test Buyer", address: "1 Test Street", apt_number: "", city: "Testville", state: "Test", zip_code: "00000"}) }
    readonly property bool isNew: kind === "new"
    steps: [
        {name: "idle", settle: 3000, start: function() {}, done: function() { return true }},
        {name: "login", start: function() {
            if (driver.isNew) Backend.loginWithWalletFile(Wallet, made.buyer.file, password, User, driver)
            else driver.events.login = Backend.loginWithWalletFile(Wallet, made.buyer.file, password, User)
        }, done: function() { return driver.events.login === 0 && User.logged }},
        {name: "seller page", settle: 3000, limit: 90000, start: function() {
            open("qrc:/qml/pages/ProfilePage.qml", {"messagesModel": {"sender_id": made.seller.id}})
        }, done: function() { return has("GridView", 20) }},
        {name: "messages page", settle: 3000, limit: 90000, start: function() {
            open("qrc:/qml/pages/subpages/MessagesPage.qml")
        }, done: function() { return page().messages === 15 }},
        {name: "inventory page", settle: 3000, limit: 90000, start: function() {
            open("qrc:/qml/pages/subpages/StorePage.qml")
        }, done: function() { return has("ListView", 20) }},
        {name: "orders page", settle: 3000, start: function() {
            open("qrc:/qml/pages/subpages/OrdersPage.qml")
        }, done: function() { return true }},
        {name: "publish listing", limit: 90000, start: function() {
            // the same calls the listing dialog makes, with one image (it requires at least one)
            const path = "/tmp/gbg/item.png"
            const image = driver.isNew ? path : Backend.uploadImageToObject(path, 0)
            const r = User.listProduct("Bench published", "Published while measuring", 1.0, [], "", 0, [], [], [image],
                                       5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])
            if (!driver.isNew) {
                Backend.saveProductThumbnail(image.source, r)
                Backend.saveProductImage(image.source, r)
                driver.events.listed = !!r
            }
            Bench.log("started publish=" + r)
        }, done: function() { return driver.events.listed === true }},
        {name: "send message", limit: 90000, start: function() {
            const r = User.sendMessage(made.seller.id, "bench reply", made.sellerPublic)
            if (!driver.isNew) driver.events.sent = true
            Bench.log("started message=" + r)
        }, done: function() { return driver.events.sent === true }},
        {name: "change stock", limit: 90000, start: function() {
            User.setStockQuantity(made.own[0], 3)
        }, done: function() { return !driver.isNew || !User.editingInventory }},
        {name: "rate seller", limit: 90000, start: function() {
            User.rateSeller(made.seller.id, 1, "bench rating")
        }, done: function() { return !driver.isNew || !User.rating }},
        {name: "place order", limit: 90000, start: function() {
            driver.events.cartBefore = User.cartQuantity
            User.createOrder(shipping())
        }, done: function() { return !User.ordering && User.cartQuantity === 0 }},
        {name: "after", settle: 100, start: function() {
            Bench.log("cart before=" + driver.events.cartBefore + " after=" + User.cartQuantity)
        }, done: function() { return true }}
    ]
}
