// Pictures: what every picture on a page ends up as (Image.Ready = 1, Error = 3).
import QtQuick 2.12

Driver {
    id: driver
    readonly property var made: loadData()
    readonly property string tag: Bench.env("NS_TAG")
    function pictures(name) {
        const found = items(o => o.status !== undefined && o.source !== undefined && String(o.source).indexOf("image://") === 0 && String(o.source).indexOf("wallet_qr") < 0)
        Bench.log("pictures " + tag + " " + name + " " + JSON.stringify(found.map(o => {
            const id = decodeURIComponent(String(o.source))
            let which = "other"
            made.sold.concat(made.own).forEach((k, i) => { if (id.indexOf(k) >= 0) which = "listing" + i })
            if (id.indexOf("image://avatar") === 0) which = "avatar"
            const fallback = items(c => c !== o && String(c.source).indexOf("qrc:") === 0, o).length
            return {which: which, status: o.status, placeholder: fallback > 0}
        })))
        Bench.shot(tag + "-" + name)
    }
    function page(name, go) { return {name: name, run: go, wait: 5000, after: function() { driver.pictures(name) }} }
    steps: {
        const all = [{name: "login", run: function() {
            driver.check(Backend.loginWithWalletFile(Wallet, made.buyer.file, password, User) === 0, "login")
        }}]
        all.push(page("home", function() { open("qrc:/qml/pages/HomePage.qml") }))
        all.push(page("seller", function() { open("qrc:/qml/pages/ProfilePage.qml", {"productModel": Backend.getInventory(made.seller.id, false)[0]}) }))
        for (let i = 0; i < 3; i++) all.push(page("product" + i, function() {
            const l = Backend.getInventory(made.seller.id, false).filter(x => x.key === made.sold[i])[0]
            open("qrc:/qml/pages/ProductPage.qml", {"model": l})
        }))
        return all
    }
}
