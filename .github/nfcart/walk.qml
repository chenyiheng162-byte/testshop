// Walks the real window: home page, product page, cart, checkout. Clicks are X11 mouse clicks.
// After each step it prints what the window shows next to what client.sqlite3 holds.
import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Window 2.12

Item {
    id: driver
    property var steps: []
    property int index: -1
    property int started: 0
    property int shot: 0
    readonly property string run: Bench.env("NS_RUN")
    readonly property string work: Bench.env("NS_WORK")
    readonly property string out: Bench.env("NS_SHOTS")
    readonly property string faults: Bench.env("NS_FAULT")
    readonly property string password: "benchpassword1"
    property var data_: null
    property int box_: 0

    function find(item, test, depth) {
        if (!item || depth > 60) return null
        if (item.visible !== false && test(item)) return item
        const kids = item.children || []
        for (let i = 0; i < kids.length; i++) { const r = find(kids[i], test, depth + 1); if (r) return r }
        if (item.contentItem && kids.indexOf !== undefined) {
            let inside = false
            for (let j = 0; j < kids.length; j++) if (kids[j] === item.contentItem) inside = true
            if (!inside) return find(item.contentItem, test, depth + 1)
        }
        return null
    }
    function texts(item, list, depth) {
        if (!item || depth > 60 || item.visible === false) return list
        const type = String(item)
        if (/Label|Button|QQuickText\(/.test(type) && typeof item.text === "string" && item.text.length)
            list.push(item.text + (/Button/.test(type) && !item.enabled ? " [off]" : ""))
        if (/Button/.test(type)) return list
        const kids = item.children || []
        for (let i = 0; i < kids.length; i++) texts(kids[i], list, depth + 1)
        if (item.contentItem) {
            let inside = false
            for (let j = 0; j < kids.length; j++) if (kids[j] === item.contentItem) inside = true
            if (!inside) texts(item.contentItem, list, depth + 1)
        }
        return list
    }
    function button(label, nth) {
        let seen = 0
        return find(pageStack.currentItem, function(i) {
            if (!/Button/.test(String(i)) || String(i.text).toLowerCase() !== label.toLowerCase()) return false
            return seen++ === (nth || 0)
        }, 0)
    }
    function click(item, what) {
        if (!item) { Bench.log("missing " + what); return false }
        const p = item.mapToGlobal(item.width / 2, item.height / 2)
        if (item.enabled === false) { Bench.log("disabled " + what); return false }
        if (p.x > 0 && p.y > 0 && p.x < 1590 && p.y < 1190 && item.width > 0) {
            Bench.sh("xdotool mousemove " + Math.round(p.x) + " " + Math.round(p.y) + " click 1")
            Bench.log("click " + what + " (mouse)")
        } else {
            if (/MouseArea/.test(String(item))) item.clicked(null); else item.clicked()
            Bench.log("click " + what + " (signal, off screen at " + Math.round(p.x) + "," + Math.round(p.y) + ")")
        }
        return true
    }
    function cards(item, list, depth) {
        if (!item || depth > 60) return list
        if (/QQuickMouseArea/.test(String(item)) && item.parent && item.parent.parent && item.parent.parent.implicitWidth === 200) list.push(item)
        const kids = item.children || []
        for (let i = 0; i < kids.length; i++) cards(kids[i], list, depth + 1)
        if (item.contentItem) {
            let inside = false
            for (let j = 0; j < kids.length; j++) if (kids[j] === item.contentItem) inside = true
            if (!inside) cards(item.contentItem, list, depth + 1)
        }
        return list
    }
    // the cards have no name on screen, so open each one to find the listing, then click that one
    function card(key) {
        const all = cards(pageStack.currentItem, [], 0)
        for (let i = 0; i < all.length; i++) {
            pageStack.lastPushedSource = ""
            all[i].clicked(null)
            const found = pageStack.currentItem.model && pageStack.currentItem.model.key === key
            pageStack.pop(StackView.Immediate)
            if (found) { pageStack.lastPushedSource = ""; return all[i] }
        }
        Bench.log("cards on the home page: " + all.length)
        return null
    }
    function home() {
        while (pageStack.depth > 1) pageStack.pop(null, StackView.Immediate)
        pageStack.lastPushedSource = ""
        pageStack.pushPage("qrc:/qml/pages/HomePage.qml", StackView.Immediate)
    }
    function cartPage() {
        pageStack.lastPushedSource = ""
        pageStack.pushPage("qrc:/qml/pages/CartPage.qml", StackView.Immediate)
    }
    function db() {
        const f = work + "/db.txt"
        Bench.sh("sqlite3 -separator ' ' \"$(find $HOME/.config -name client.sqlite3 | head -1)\" 'select listing_key, quantity from cart_item order by id' > " + f)
        return Bench.read(f).trim().split("\n").filter(l => l).map(l => {
            const parts = l.split(" ")
            return name(parts[0]) + "=" + parts[1]
        }).join(" ")
    }
    function name(key) {
        for (const n in data_.keys) if (data_.keys[n] === key) return n
        return key.slice(0, 8)
    }
    function puts() {
        return Bench.read(Bench.env("NS_PUTS")).split("\n").filter(l => l).map(l => {
            try {
                const o = JSON.parse(l)
                if (o.metadata !== "order") return null
                return (o.items || []).map(i => name(i.product_id || i.listing_key || i.key || "?") + "x" + i.quantity).join("+") + " notes=" + JSON.stringify(o.notes === undefined ? o : o.notes)
            } catch (e) { return "unreadable " + l.slice(0, 80) }
        }).filter(x => x)
    }
    function obs(label) {
        const message = messageBox.visible ? messageBox.text : ""
        const state = {step: label, message: message, badge: User.cartQuantity, db: db(), orders: puts(), page: texts(pageStack.currentItem, [], 0).slice(0, 40)}
        if (String(pageStack.currentItem).indexOf("CartPage") < 0 && String(pageStack.currentItem).indexOf("Checkout") < 0) delete state.page
        Bench.log("obs " + JSON.stringify(state))
        Bench.sh("import -window root " + out + "/" + run + "-" + (++shot < 10 ? "0" : "") + shot + ".png")
        if (messageBox.visible) { messageBox.text = ""; messageBox.close() }
    }
    function clearRows() {
        Bench.sh("sqlite3 \"$(find $HOME/.config -name client.sqlite3 | head -1)\" 'delete from cart_item'")
    }
    function fault(text) { Bench.write(faults, text) }
    function login() {
        let e = -1
        for (let i = 0; i < 5 && !User.logged; i++) {
            if (i) Bench.sh("sleep 3")
            e = Backend.loginWithWalletFile(Wallet, data_.buyer.file, password, User)
        }
        Bench.log("login=" + e + " logged=" + User.logged + " cartQuantity=" + User.cartQuantity)
    }

    function register(file, displayName) {
        if (Wallet.isOpened()) Wallet.close()
        Wallet.createRandomWallet(password, password, work + "/" + file)
        if (!Wallet.isOpened()) throw "no wallet"
        const r = Backend.registerUser(Wallet, displayName, User, {})
        if (!r[0]) throw "register: " + r[1]
        return {id: User.getId(), file: work + "/" + file}
    }
    function list(title, quantity, price, currency) {
        return User.listProduct(title, "Test listing " + title, 1.25, [], "", 0, [], [], [], quantity, price, currency,
                                "New", "Worldwide", quantity, [0], [0], [0], [], [], [])
    }
    function seed() {
        const a = register("sellerA", "benchsellera")
        const keys = {a1: list("Alpha one", 5, 0.5, "XMR"), a2: list("Alpha two", 3, 20, "USD")}
        const b = register("sellerB", "benchsellerb")
        keys.b1 = list("Bravo one", 5, 1.0, "XMR")
        const buyer = register("buyer", "benchbuyer")
        Bench.write(work + "/data.json", JSON.stringify({buyer: buyer, sellerA: a, sellerB: b, keys: keys}))
        Bench.log("seeded " + JSON.stringify(keys))
    }

    // add one listing through the home page card and the product page button
    function addSteps(n, quantity, label, pre) {
        return [
            {start: function() { home() }, wait: 3000},
            {start: function() { pageStack.lastPushedSource = ""; click(card(data_.keys[n]), "card " + n) }, wait: 2000},
            {start: function() {
                if (pageStack.currentItem.model) return
                const c = card(data_.keys[n])
                if (c) { pageStack.lastPushedSource = ""; c.clicked(null); Bench.log("opened " + n + " by signal, the mouse click did not land") }
            }, wait: 2000},
            {start: function() {
                Bench.log("page now: " + String(pageStack.currentItem).split("(")[0] + " " + (pageStack.currentItem.model ? name(pageStack.currentItem.model.key) : ""))
                const box = find(pageStack.currentItem, function(i) { return /SpinBox/.test(String(i)) }, 0)
                if (!box) { Bench.log("no quantity box for " + n); return }
                box.value = quantity
                Bench.log("quantity box " + box.value + " (to " + box.to + ")")
                if (pre !== undefined) fault(pre.replace("%", data_.keys[n]))
            }, wait: 500},
            {start: function() { box_ = User.cartQuantity; messageBox.text = ""; click(button("Add to cart"), "Add to cart " + n) }, wait: 2500},
            {start: function() {
                const b = button("Add to cart")
                if (b && !messageBox.visible && (box_ === User.cartQuantity)) { b.clicked(); Bench.log("Add to cart " + n + " by signal, the mouse click did not land") }
            }, wait: 2000},
            {start: function() { obs(label); fault("") }, wait: 500}
        ]
    }
    function checkoutSteps(label, rules) {
        return [
            {start: function() { home(); cartPage() }, wait: 1500},
            {start: function() { click(button("Checkout"), "Checkout") }, wait: 1500},
            {start: function() {
                Bench.sh(": > " + Bench.env("NS_PUTS"))
                fault(rules())
                click(button("Place order"), "Place order")
            }, wait: 4000},
            {start: function() { obs(label); fault("") }, wait: 500},
            {start: function() { home(); cartPage() }, wait: 1500},
            {start: function() { obs(label + ": cart page afterwards") }, wait: 500}
        ]
    }

    property int bad_: 0
    function check(ok, what) { Bench.log((ok ? "PASS " : "FAIL ") + what); if (!ok) bad_++ }
    function q(sql) {
        Bench.write(work + "/q.sql", sql)
        Bench.sh("for f in $(find $HOME/.config/neroshop -name '*.sqlite3'); do sqlite3 $f '.tables' | grep -q hash_table && sqlite3 $f < " + work + "/q.sql; done > " + work + "/q.txt 2>&1")
        return Bench.read(work + "/q.txt").replace(/\n$/, "")
    }
    function record(key) { return q("select value from hash_table where key='" + key + "';") }
    function keyOf(term, content) { return q("select key from mappings where search_term='" + term + "' and content='" + content + "' limit 1;").split("\n")[0] }
    property int n_: 0
    function fresh() { n_++; return ("0000000000000000000000000000000000000000000000000000000000000000" + (Bench.now() * 100 + n_)).slice(-64) }
    // does the daemon keep this record?
    function kept(value) { const k = fresh(); Bench.rawPut(k, value); const r = record(k) === value; Bench.rawRemove(k); return r }
    function changed(value, f) { const o = JSON.parse(value); f(o); return JSON.stringify(o) }
    function signIn(who) {
        if (Wallet.isOpened()) Wallet.close()
        const e = Backend.loginWithWalletFile(Wallet, data_[who].file, password, User)
        Bench.log("login " + who + " " + e); return e === 0
    }
    function mutations(u, l, r) { return [
        ["user, other public key", changed(u, o => o.public_key = "-----BEGIN PUBLIC KEY-----\nMIIB\n-----END PUBLIC KEY-----\n")],
        ["user, other display name", changed(u, o => o.display_name = "someoneelse")],
        ["user, avatar added", changed(u, o => o.avatar = {name: "x.png", size: 5, pieces: ["a"], piece_size: 5})],
        ["listing, other price", changed(l, o => o.price = 0.01)],
        ["listing, other quantity", changed(l, o => o.quantity = 99)],
        ["listing, other description", changed(l, o => o.product.description = "changed")],
        ["listing, later expiry", changed(l, o => o.expiration_date = "2099-01-01T00:00:00Z")],
        ["rating, other score", changed(r, o => o.score = 1 - o.score)],
        ["rating, other seller", changed(r, o => o.seller_id = data_.sellerB.id)]] }
    function sigOldSeed() {
        const a = register("sellerA", "benchsellera"), l = list("Alpha one", 5, 0.5, "XMR")
        const b = register("sellerB", "benchsellerb")
        const c = register("buyer", "benchbuyer"); User.rateSeller(a.id, 1, "good seller")
        const d = {buyer: c, sellerA: a, sellerB: b, keys: {a1: l}, userA: keyOf(a.id, "user"), userB: keyOf(b.id, "user"), rating: keyOf(a.id, "seller_rating")}
        d.old = [record(d.userA), record(l), record(d.rating)]
        Bench.write(work + "/data.json", JSON.stringify(d))
        check(d.old.every(x => x.length > 100), "old program: user, listing and rating stored")
    }
    function sigOldTamper() { for (const m of mutations(data_.old[0], data_.old[1], data_.old[2])) Bench.log("OLD PROGRAM " + (kept(m[1]) ? "ACCEPTS " : "rejects ") + m[0]) }
    function sigNew() {
        check(!kept(data_.old[0]) && !kept(data_.old[1]) && !kept(data_.old[2]), "records signed the old way are rejected")
        signIn("sellerA")
        const u = record(data_.userA), uo = JSON.parse(u), oo = JSON.parse(data_.old[0])
        check(u !== data_.old[0] && kept(u), "account A signed again on sign-in, same key")
        check(uo.public_key === oo.public_key && uo.display_name === oo.display_name && uo.created_at === oo.created_at, "account A keeps its key, name and date")
        signIn("sellerA"); check(record(data_.userA) === u, "a second sign-in changes nothing")
        check(JSON.parse(record(data_.userB)).public_key === "EVIL", "(setup) stored public key of B was swapped")
        signIn("sellerB"); const ub = record(data_.userB)
        check(kept(ub) && JSON.parse(ub).public_key.indexOf("BEGIN PUBLIC KEY") > 0, "account B gets its own public key back")
        signIn("sellerA")
        User.setStockQuantity(data_.keys.a1, 3); check(record(data_.keys.a1) === data_.old[1], "stock of an old listing is not changed")
        User.delistProduct(data_.keys.a1); check(record(data_.keys.a1) === "", "an old listing can be delisted")
        const l = list("Alpha again", 5, 0.5, "XMR"); check(l.length === 64 && kept(record(l)), "a new listing is accepted")
        User.setStockQuantity(l, 4); const lv = record(l)
        check(JSON.parse(lv).quantity === 4 && kept(lv), "stock change is signed and accepted")
        Bench.sh("sleep 2"); User.setStockQuantity(l, 2); check(JSON.parse(record(l)).quantity === 2, "second stock change")
        signIn("buyer")
        User.rateSeller(data_.sellerA.id, 0, "changed my mind"); let r = record(data_.rating)
        check(kept(r) && JSON.parse(r).score === 0 && JSON.parse(r).comments === "changed my mind", "an old rating can be changed")
        User.rateSeller(data_.sellerB.id, 1, "fine"); const rb = record(keyOf(data_.sellerB.id, "seller_rating"))
        check(rb.length > 100 && kept(rb), "a new rating is accepted")
        check([u, lv, r].every(x => kept(JSON.stringify(JSON.parse(x)))), "(control) records rebuilt here unchanged are accepted")
        const o = JSON.parse(lv), back = {}; Object.keys(o).reverse().forEach(k => back[k] = o[k])
        check(kept(JSON.stringify(back)), "the order of the fields does not matter")
        for (const m of mutations(u, lv, r)) check(!kept(m[1]), "rejected: " + m[0])
        check(!kept(lv.replace(/}$/, ',"x":' + Bench.deep(100000) + "}")), "rejected: nested 100000 deep")
        check(kept(lv), "the daemon still answers")
        const nu = register("newuser", "benchnew"); check(kept(record(keyOf(nu.id, "user"))), "a new account is accepted")
        Bench.log("SIG " + (bad_ ? bad_ + " FAILED" : "ALL PASSED"))
    }
    function setCheck() {
        const a = register("s", "benchsets"), l = list("Alpha one", 5, 0.5, "XMR")
        User.setStockQuantity(l, 3); Bench.log("SET stock 5 to 3, stored: " + JSON.parse(record(l)).quantity)
        Bench.sh("sleep 2"); User.setStockQuantity(l, 7); Bench.log("SET stock 3 to 7, stored: " + JSON.parse(record(l)).quantity)
        register("b", "benchsetb")
        User.rateSeller(a.id, 1, "good"); Bench.sh("sleep 2"); User.rateSeller(a.id, 0, "bad")
        const r = JSON.parse(record(keyOf(a.id, "seller_rating"))); Bench.log("SET seller rating 1 to 0, stored: " + r.score + " " + r.comments)
        User.rateItem(l, 5, "nice"); Bench.sh("sleep 2"); User.rateItem(l, 2, "meh")
        const k = q("select key from mappings where content='product_rating' limit 1;").split("\n")[0], i = JSON.parse(record(k)); Bench.log("SET product rating 5 to 2, stored: " + i.stars + " " + i.comments)
        if (Wallet.isOpened()) Wallet.close(); Backend.loginWithWalletFile(Wallet, a.file, password, User)
        User.delistProduct(l); Bench.log("SET delisted, stored: " + (record(l) || "nothing"))
    }
    function plan() {
        if (run === "sig-oldseed") return [{start: sigOldSeed, wait: 1500}]
        if (run === "set-check") return [{start: setCheck, wait: 1500}]
        if (run === "sig-oldtamper" || run === "sig-new") { data_ = JSON.parse(Bench.read(work + "/data.json")); return [{start: run === "sig-new" ? sigNew : sigOldTamper, wait: 1500}] }
        if (run === "seed") return [{start: seed, wait: 3000}]
        data_ = JSON.parse(Bench.read(work + "/data.json"))
        fault("")
        const k = data_.keys
        let s = []
        if (run === "shop") {
            s.push({start: login, wait: 3000})
            s = s.concat(addSteps("a1", 2, "add a1 x2"))
            s = s.concat(addSteps("a1", 5, "a1 has 2, stock now reads 4, ask for 5 more", "get-stock % 4"))
            s = s.concat(addSteps("a2", 2, "add a2 x2"))
            s = s.concat(addSteps("b1", 3, "add b1 x3"))
            s.push({start: function() { home(); cartPage() }, wait: 2000})
            s.push({start: function() { obs("cart page") }, wait: 500})
            s.push({start: function() { click(button("−1", 0), "minus one, first row") }, wait: 1500})
            s.push({start: function() { obs("after minus one") }, wait: 500})
            s.push({start: function() { click(button("Remove", 1), "Remove, second row") }, wait: 1500})
            s.push({start: function() { obs("after remove") }, wait: 500})
            s.push({start: function() { User.addToCart(k.a1, 2); User.addToCart(k.a2, 2); User.addToCart(k.b1, 1) }, wait: 2000})
            s.push({start: function() { obs("cart saved before sign-in run") }, wait: 500})
        } else if (run === "reload") {
            // sign in again while a1 stock reads 1, a2 reads 0 and b1 gets no reply
            s.push({start: function() {
                const sql = "sqlite3 \"$(find $HOME/.config -name client.sqlite3 | head -1)\" \""
                const row = function(key, n, seller) { return "insert into cart_item(cart_id,listing_key,quantity,seller_id) select uuid,'" + key + "'," + n + ",'" + seller + "' from cart where user_id='" + data_.buyer.id + "';" }
                clearRows()
                Bench.sh(sql + row(k.a2, 2, data_.sellerA.id) + row(k.a1, 3, data_.sellerA.id) + row(k.b1, 1, data_.sellerB.id) + "\"")
                Bench.log("saved before sign-in: " + db())
                fault("get-stock " + k.a1 + " 1\nget-stock " + k.a2 + " 0\nget-drop " + k.b1)
                login()
            }, wait: 3000, again: true})
            s.push({start: function() { home(); cartPage() }, wait: 2000})
            s.push({start: function() { obs("cart page after sign-in") }, wait: 500})
        } else if (run === "checkout") {
            clearRows()
            s.push({start: login, wait: 3000})
            s.push({start: function() { User.addToCart(k.a1, 1); User.addToCart(k.a2, 1); home(); cartPage() }, wait: 2000})
            s.push({start: function() { obs("cart with two lines of seller A") }, wait: 500})
            s = s.concat(checkoutSteps("checkout, no reply for a2 lookup", function() { return "get-drop " + k.a2 }))
            s.push({start: function() { User.addToCart(k.b1, 1); home(); cartPage() }, wait: 2000})
            s.push({start: function() { obs("cart with two sellers") }, wait: 500})
            s = s.concat(checkoutSteps("checkout, all lookups answered", function() { return "" }))
        } else if (run === "newdevice") {
            // signed in on a database that has no cart row yet
            Bench.sh("sqlite3 \"$(find $HOME/.config -name client.sqlite3 | head -1)\" 'delete from cart_item; delete from cart'")
            s.push({start: login, wait: 3000})
            s.push({start: function() { User.addToCart(k.a1, 2); home(); cartPage() }, wait: 2000})
            s.push({start: function() { obs("first cart of this database") }, wait: 500})
            s.push({start: function() { click(button("\u22121", 0), "minus one") }, wait: 1500})
            s.push({start: function() { obs("after minus one") }, wait: 500})
            s = s.concat(checkoutSteps("first order from a new cart", function() { return "" }))
        } else if (run === "register") {
            // register and use the cart in the same session, without signing in again
            s.push({start: function() { register("newbuyer", "benchnewbuyer") }, wait: 4000})
            s.push({start: function() { User.addToCart(k.a1, 2); User.addToCart(k.b1, 1); home(); cartPage() }, wait: 2000})
            s.push({start: function() { obs("cart right after registering") }, wait: 500})
            s.push({start: function() { click(button("\u22121", 0), "minus one") }, wait: 1500})
            s.push({start: function() { obs("after minus one") }, wait: 500})
            s.push({start: function() { click(button("Remove", 1), "Remove, second row") }, wait: 1500})
            s.push({start: function() { obs("after remove") }, wait: 500})
        } else if (run === "stale") {
            clearRows()
            s.push({start: login, wait: 3000})
            s = s.concat(addSteps("a1", 5, "empty cart, page shows 5, stock now reads 2, ask for 5", "get-stock % 2"))
        }
        return s
    }

    Timer {
        interval: 100; repeat: true; running: true
        property var queue: null
        onTriggered: {
            try {
                if (queue === null) {
                    if (Bench.now() < 6000) return
                    const w = pageStack.Window.window
                    w.x = 0; w.y = 0; w.width = 1600; w.height = 1180
                    queue = driver.plan()
                    driver.started = Bench.now()
                    return
                }
                if (driver.index >= 0 && Bench.now() - driver.started < queue[driver.index].wait) return
                if (driver.index >= 0 && queue[driver.index].again) {
                    Bench.log("after sign-in: badge=" + User.cartQuantity + " db=" + driver.db())
                }
                driver.index++
                if (driver.index >= queue.length) {
                    Bench.log("end " + driver.run); Bench.quit(); return
                }
                driver.started = Bench.now()
                queue[driver.index].start()
                driver.started = Bench.now()
            } catch (e) { Bench.log("exception step " + driver.index + ": " + e + " " + e.lineNumber) }
        }
    }
}
