import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Window 2.12
import neroshop.ListingsModel 1.0
Item {
    id: driver
    property int index: -1
    property int started: 0
    readonly property var terms: ["shoes", "red shoes", "shoes red", "mouse wireless", "red sho", "15\" case", "\"red shoes\"", "salt & pepper", "Joyner's", "t-shirt", "red mouse", "wirel", "&", ""]
    ListingsModel { id: model; active: true }
    function list(title) {
        return User.listProduct(title, "Test listing", 1.0, [], "", 0, [], [], [], 5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])
    }
    function seed() {
        const w = Bench.env("NS_WORK")
        Wallet.createRandomWallet("benchpassword1", "benchpassword1", w + "/seller")
        const r = Backend.registerUser(Wallet, "benchseller", User, {})
        if (!r[0]) throw "register: " + r[1]
        for (const t of ["Red Running Shoes", "Blue Shoes", "Wireless Mouse", "iPhone 15 Pro Case", "Joyner's album", "T-Shirt black", "Salt & Pepper Set"]) Bench.log("listed " + t + " " + String(list(t)).length)
    }
    function result() {
        const names = []
        for (let i = 0; i < model.count; i++) names.push(model.get(i).product_name)
        Bench.log("search [" + model.searchTerm + "] -> " + names.sort().join(" | "))
    }
    Timer {
        interval: 100; repeat: true; running: true
        onTriggered: {
            try {
                if (index < 0) {
                    if (Bench.now() < 6000) return
                    const w = pageStack.Window.window
                    w.x = 0; w.y = 0; w.width = 1600; w.height = 1180
                    seed(); index = 0; started = Bench.now(); model.searchTerm = "-"; return
                }
                if (Bench.now() - started < 3000) return
                if (index > 0 && index <= terms.length) result()
                if (index < terms.length) model.searchTerm = terms[index]
                else if (index === terms.length) {
                    pageStack.pushPageWithProperties("qrc:/qml/pages/CatalogPage.qml", {"searchTerm": "red shoes"}, StackView.Immediate)
                } else {
                    Bench.log("page [red shoes] count " + pageStack.currentItem.model.count)
                    Bench.sh("import -window root " + Bench.env("NS_SHOTS") + "/page.png")
                    Bench.log("end"); Bench.quit()
                }
                index++; started = Bench.now()
            } catch (e) { Bench.log("exception " + e); Bench.quit() }
        }
    }
}
