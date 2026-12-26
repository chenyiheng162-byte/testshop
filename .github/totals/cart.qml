// Makes local test data through the app itself, then waits for real mouse clicks.
import QtQuick 2.12

Item {
    id: driver
    property int phase: 0
    readonly property string password: "testpassword1"
    readonly property string work: Bench.env("NS_WORK")

    function register(name) {
        if (Wallet.isOpened()) Wallet.close()
        Wallet.createRandomWallet(password, password, work + "/" + name)
        if (!Wallet.isOpened()) throw "no wallet"
        const r = Backend.registerUser(Wallet, name, User, {})
        if (!r[0]) throw "register: " + r[1]
    }
    function list(name, price, currency) {
        return User.listProduct(name, name, 1.0, [], "", 0, [], [], [], 10, price, currency,
                                "New", "Worldwide", 5, [0], [0], [0], [], [], [])
    }
    function find(item, text, depth) {
        if (!item || depth > 30) return null
        if (item.text === text && item.clicked !== undefined) return item
        const kids = item.children || []
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], text, depth + 1)
            if (found) return found
        }
        return item.contentItem && kids.length === 0 ? find(item.contentItem, text, depth + 1) : null
    }
    function report(text) {
        const button = find(pageStack.currentItem, text, 0)
        if (!button || button.width < 10) return false
        const p = button.mapToGlobal(button.width / 2, button.height / 2)
        Bench.log("button " + text + " " + Math.round(p.x) + " " + Math.round(p.y))
        return true
    }
    function setup() {
        register("testbuyer")
        const buyerFile = work + "/testbuyer"
        register("testseller")
        const usd = list("Paper notebook", 50, "USD")
        const xmr = list("Desk lamp", 0.25, "XMR")
        Wallet.close()
        const error = Backend.loginWithWalletFile(Wallet, buyerFile, password, User)
        const a = User.addToCart(usd, 2)
        const b = User.addToCart(xmr, 1)
        Bench.log("setup login=" + error + " addUSD=" + a + " addXMR=" + b + " cartQuantity=" + User.cartQuantity)
        pageStack.pushPage("qrc:/qml/pages/CartPage.qml")
    }
    Timer {
        interval: 1500; repeat: true; running: true
        onTriggered: {
            try {
                if (driver.phase === 0) { driver.phase = -1; driver.setup(); driver.phase = 1 }
                else if (driver.phase === 1 && driver.report("checkout")) driver.phase = 2
                else if (driver.phase === 2 && driver.report("Place order")) driver.phase = 3
                else if (driver.phase === 3 && User.cartQuantity === 0) { Bench.log("ordered"); driver.phase = 4 }
            } catch (e) { Bench.log("error " + e) }
        }
    }
}
