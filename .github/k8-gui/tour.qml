// i18n: every page in en, zh_CN and ja_JP, switching in Settings while pages are up.
import QtQuick 2.12

Driver {
    id: driver
    readonly property var codes: ["en", "zh_CN", "ja_JP"]
    readonly property var made: loadData()
    function shoot(tag) { Bench.shot(tag); audit(tag) }
    function pick(index) {
        const box = settingsDialog.language
        box.currentIndex = index
        box.activated(index)
    }
    function settingsSteps(lang) {
        const out = []
        for (let t = 0; t < 3; t++) out.push({name: lang + " settings " + t, run: function() {
            settingsDialog.open(); settingsDialog.currentIndex = t
        }, after: function() { driver.shoot(lang + "-settings" + t) }})
        out.push({name: lang + " close settings", run: function() { settingsDialog.close() }, wait: 500})
        return out
    }
    function page(lang, name, go) {
        return {name: lang + " " + name, run: go, wait: 2500, after: function() { driver.shoot(lang + "-" + name) }}
    }
    function pages(lang) {
        const listing = () => Backend.getInventory(made.seller.id, false)[0]
        const tab = i => { const bar = one(o => o.buttonAt !== undefined && o.model !== undefined, "tab bar"); bar.buttonAt(i).checked = true }
        return [
            page(lang, "home", function() { open("qrc:/qml/pages/HomePage.qml") }),
            page(lang, "catalog", function() { open("qrc:/qml/pages/CatalogPage.qml") }),
            page(lang, "product", function() { open("qrc:/qml/pages/ProductPage.qml", {"model": listing()}) }),
            page(lang, "seller", function() { open("qrc:/qml/pages/ProfilePage.qml", {"productModel": listing()}) }),
            page(lang, "wallet-history", function() { open("qrc:/qml/pages/subpages/WalletPage.qml") }),
            page(lang, "wallet-send", function() { tab(1) }),
            page(lang, "wallet-receive", function() { tab(2) }),
            page(lang, "store", function() { open("qrc:/qml/pages/subpages/StorePage.qml") }),
            {name: lang + " inventory tab", run: function() { tab(1) }},
            page(lang, "add-item", function() { one(o => String(o.text).indexOf("+ ") === 0 && o.clicked !== undefined, "add item").clicked() }),
            {name: lang + " close add item", run: function() { one(o => o.text === qsTranslate("ProductDialog", "Cancel") && o.clicked !== undefined, "cancel").clicked() }, wait: 500},
            page(lang, "messages", function() { open("qrc:/qml/pages/subpages/MessagesPage.qml") }),
            page(lang, "orders", function() { open("qrc:/qml/pages/subpages/OrdersPage.qml") }),
            page(lang, "account", function() { open("qrc:/qml/pages/subpages/AccountPage.qml") }),
            page(lang, "cart", function() { open("qrc:/qml/pages/CartPage.qml") })
        ]
    }
    steps: {
        let all = [{name: "start", after: function() {
            driver.check(Languages.code === "en", "fresh profile starts in English: " + Languages.code)
            driver.shoot("en-main")
        }}]
        all = all.concat(settingsSteps("en"))
        for (let l = 1; l < 3; l++) {
            const lang = codes[l]
            all.push({name: lang + " switch with Settings open", run: function() {
                pageStack.pop(null); settingsDialog.open(); settingsDialog.currentIndex = 0; driver.pick(l)
            }, after: function() {
                driver.check(Languages.code === lang, "switched to " + lang)
                driver.check(Settings.getString("language") === lang, "saved " + lang)
                driver.shoot(lang + "-switched")
            }})
            all.push({name: lang + " main", run: function() { settingsDialog.close() }, after: function() { driver.shoot(lang + "-main") }})
            all = all.concat(settingsSteps(lang))
        }
        all.push({name: "login", run: function() {
            driver.check(Backend.loginWithWalletFile(Wallet, made.buyer.file, password, User) === 0, "login")
        }})
        all.push(node())
        // a page that is already open must follow the language at once
        all.push({name: "live switch", run: function() { driver.pick(0); open("qrc:/qml/pages/subpages/StorePage.qml") }, after: function() { driver.shoot("live-en") }})
        all.push({name: "live switch ja", run: function() { driver.pick(2) }, after: function() {
            driver.check(items(o => o.text === qsTranslate("StorePage", "Inventory")).length > 0 && qsTranslate("StorePage", "Inventory") !== "Inventory", "open page retranslated")
            driver.shoot("live-ja")
        }})
        for (let l = 0; l < 3; l++) {
            all.push({name: "pages in " + codes[l], run: function() { driver.pick(l) }, wait: 500})
            all = all.concat(pages(codes[l]))
        }
        all.push({name: "leave zh_CN selected", run: function() { driver.pick(1) }})
        return all
    }
}
