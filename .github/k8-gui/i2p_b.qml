// Viewer: another profile with an empty datastore, so the picture can only come over I2P.
import QtQuick 2.12

Driver {
    id: driver
    readonly property string key: Bench.read(work + "/published")
    readonly property var made: loadData()
    function listing() { return Backend.getInventory(made.seller.id, false).filter(x => x.key === key)[0] }
    function ready() { return items(o => o.status !== undefined && String(o.source).indexOf("image://listing") === 0).filter(o => o.status === 1).length }
    function attempt(n) {
        return {name: "view " + n, run: function() {
            if (driver.done) return
            open("qrc:/qml/pages/ProductPage.qml", {"model": listing()})
        }, until: function() { return ready() > 0 }, limit: 70000, wait: 3000, after: function() {
            if (ready() > 0 && !driver.done) { driver.done = true; Bench.log("i2p picture shown on attempt " + n + ", ready=" + ready()); Bench.shot("i2p-received") }
        }}
    }
    property bool done: false
    steps: {
        const all = [{name: "wait for SAM", wait: 120000, limit: 140000},
            {name: "register viewer", run: function() {
                Wallet.createRandomWallet(password, password, work + "/viewer")
                const r = Backend.registerUser(Wallet, "benchviewer", User, {})
                driver.check(r[0], "viewer account " + r[1])
            }}]
        for (let n = 1; n <= 10; n++) all.push(attempt(n))
        all.push({name: "result", run: function() {
            driver.check(driver.done, "picture received from the other process over I2P")
            if (!driver.done) Bench.shot("i2p-not-received")
        }})
        return all
    }
}
