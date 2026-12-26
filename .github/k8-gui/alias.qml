// OpenAlias: confirmation before the field is filled, lookup over the proxy only.
import QtQuick 2.12

Driver {
    id: driver
    readonly property var made: loadData()
    readonly property string mode: Bench.env("NS_MODE")
    readonly property string endpoint: Bench.env("NS_ENDPOINT")
    readonly property string aliasName: Bench.env("NS_ALIAS")
    readonly property string expect: Bench.env("NS_EXPECT") || made.buyer.address
    function field() { return one(o => String(o.placeholderText) === "Receiver address or OpenAlias", "recipient field") }
    function button(text) { return one(o => o.text === text && o.clicked !== undefined, text) }
    function hits() { return Bench.read(work + "/socks.log").split("\n").filter(l => l).length }
    property int before: 0
    function dialogTexts() { return items(o => o.text !== undefined && o.paintedWidth !== undefined).map(o => String(o.text)) }
    function begin(name) {
        return {name: "open dialog " + name, run: function() {
            field().text = name
            button("Resolve").clicked()
        }, after: function() {
            byName("endpoint").text = driver.endpoint
        }}
    }
    steps: {
        let all = [{name: "login", run: function() {
            if (Bench.env("NS_NETWORK")) Wallet.setNetworkTypeByString(Bench.env("NS_NETWORK"))
            driver.check(Backend.loginWithWalletFile(Wallet, made.buyer.file, password, User) === 0, "login")
        }}, node(), {name: "send tab", run: function() { open("qrc:/qml/pages/subpages/WalletPage.qml") }},
        {name: "tab", run: function() { one(o => o.buttonAt !== undefined, "tab bar").buttonAt(1).checked = true }},
        {name: "tor proxy", run: function() { ProxyManager.useTorProxy() }}]
        all.push(begin(aliasName))
        if (mode.indexOf("stagenet") === 0) {
            const refused = "The address is invalid for this wallet network."
            all.push({name: "look up a mainnet name", run: function() { byName("lookup").clicked() },
                      until: function() { return dialogTexts().indexOf(refused) >= 0 }, limit: 90000, after: function() {
                Bench.shot(mode + "-refused")
                driver.check(!byName("useAddress").enabled && field().text === aliasName, "a mainnet address is not offered to a stagenet wallet")
                Bench.log("dialog texts " + JSON.stringify(dialogTexts()))
            }})
            return all
        }
        all.push({name: "look up", run: function() {
            driver.check(!byName("useAddress").enabled, "nothing to confirm before the lookup")
            byName("lookup").clicked()
        }, until: function() { return byName("useAddress").enabled }, wait: 1000, limit: 90000, after: function() {
            Bench.shot(mode + "-confirm")
            driver.check(field().text === aliasName, "field still holds the alias before confirmation: " + field().text.slice(0, 40))
            driver.check(dialogTexts().indexOf(expect) >= 0, "dialog shows the whole address")
            if (!byName("useAddress").enabled) Bench.log("dialog texts " + JSON.stringify(dialogTexts()))
        }})
        all.push({name: "confirm", run: function() { byName("useAddress").clicked() }, after: function() {
            driver.check(field().text === expect, "confirmed address filled in: " + field().text.slice(0, 20))
            Bench.shot(mode + "-filled")
        }})
        if (mode !== "fake") return all
        all.push(begin("noad@example.org"))
        all.push({name: "no AD flag", run: function() { byName("lookup").clicked() }, wait: 3000, after: function() {
            driver.check(!byName("useAddress").enabled && field().text === "noad@example.org", "answer without AD is refused")
            Bench.shot("fake-noad")
            button("Cancel") && byName("cancel").clicked()
        }})
        all.push({name: "tor off", run: function() { ProxyManager.useDefaultProxy(); before = hits() }, wait: 500})
        all.push(begin(aliasName))
        all.push({name: "lookup with proxy off", run: function() {
            driver.check(!byName("lookup").enabled, "Look up is disabled with Tor off")
            byName("lookup").clicked()
        }, wait: 4000, after: function() {
            Bench.shot("fake-proxy-off")
            byName("cancel").clicked()
        }})
        // the resolver itself must refuse too, not only the button
        all.push({name: "resolver without proxy", run: function() {
            const r = Qt.createQmlObject('import neroshop.OpenAlias 1.0; OpenAliasResolver {}', driver)
            r.lookup(driver.aliasName, driver.endpoint)
            driver.check(!r.busy && r.error.length > 0, "resolver refuses without the proxy: " + r.error)
        }, wait: 3000, after: function() {
            driver.check(hits() === before, "no connection while the proxy is off (" + before + " -> " + hits() + ")")
        }})
        return all
    }
}
