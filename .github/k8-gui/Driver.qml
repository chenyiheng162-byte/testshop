// Runs steps in the real window. A step: {name, run(), until(), after(), wait, limit}
import QtQuick 2.12
import QtQuick.Controls 2.12

Item {
    id: driver
    property var steps: []
    property int index: -1
    property double started: 0
    property double doneAt: 0
    property int failures: 0
    readonly property string work: Bench.env("NS_WORK")
    readonly property string password: "benchpassword1"

    function check(ok, what) { if (!ok) failures++; Bench.log((ok ? "PASS " : "FAIL ") + what) }
    function loadData() { return JSON.parse(Bench.read(work + "/data.json")) }
    function root() { return mainWindow.contentItem.parent }
    // every visible item under the window: pages, header, footer and popups
    function items(match, from) {
        const out = []
        function walk(item) {
            if (!item || !item.visible) return
            if (match(item)) out.push(item)
            const kids = item.children
            for (let i = 0; kids && i < kids.length; i++) walk(kids[i])
        }
        walk(from || root())
        return out
    }
    function one(match, what) {
        const found = items(match)
        if (!found.length) throw "not found: " + what
        return found[0]
    }
    // a regtest monerod on loopback: the Funds pages abort without any daemon (as the app's own nav bar assumes)
    function node() {
        return {name: "connect node", run: function() { Wallet.nodeConnect("127.0.0.1", "18081") },
                until: function() { return Wallet.isConnectedToDaemon() }, wait: 3000}
    }
    function type(item) { return String(item).split("(")[0].split("_QML")[0] }
    function byName(n) { return one(i => i.objectName === n, n) }
    function open(url, props) {
        if (pageStack.depth > 1) pageStack.pop(null, StackView.Immediate)
        pageStack.lastPushedSource = ""
        if (props) pageStack.pushPageWithProperties(url, props, StackView.Immediate)
        else pageStack.pushPage(url, StackView.Immediate)
    }
    // text that is cut off or wider than its box, and labels still in Latin letters only
    function audit(tag) {
        const bad = [], latin = []
        items(i => i.text !== undefined && i.paintedWidth !== undefined).forEach(t => {
            const s = String(t.text).replace(/\n/g, " ")
            if (!s.length || t.width <= 0) return
            const p = t.parent
            let why = ""
            if (t.truncated) why = "truncated"
            else if (t.paintedWidth > t.width + 2) why = "wider than itself " + Math.round(t.paintedWidth) + ">" + Math.round(t.width)
            else if (p && p.width > 8 && t.paintedWidth > p.width + 2) why = "wider than parent " + Math.round(t.paintedWidth) + ">" + Math.round(p.width)
            if (why) bad.push(why + " [" + s.slice(0, 60) + "]")
            if (/^[\x20-\x7e]+$/.test(s) && /[A-Za-z]{3}/.test(s)) latin.push(s.slice(0, 50))
        })
        Bench.log("overflow " + tag + " " + JSON.stringify(bad))
        Bench.log("latin " + tag + " " + JSON.stringify(latin.filter((v, i) => latin.indexOf(v) === i)))
    }

    function next() {
        index++
        if (index >= steps.length) { Bench.log("end failures=" + failures); Bench.quit(); return }
        const s = steps[index]
        doneAt = 0
        started = Bench.now()
        Bench.log("step " + s.name)
        try { if (s.run) s.run() } catch (e) { check(false, s.name + " exception " + e) }
    }
    Timer {
        interval: 100; repeat: true; running: true
        onTriggered: {
            if (driver.index < 0) { if (driver.started === 0) driver.started = Bench.now(); const t = Bench.now() - driver.started; if ((t > 5000 && DaemonManager.daemonConnected) || t > 90000) driver.next(); return }
            const s = driver.steps[driver.index]
            let ok = false
            try { ok = s.until ? !!s.until() : true } catch (e) { }
            if (ok && !driver.doneAt) driver.doneAt = Bench.now()
            const settled = driver.doneAt && Bench.now() - driver.doneAt >= (s.wait === undefined ? 1500 : s.wait)
            if (!settled && Bench.now() - driver.started < (s.limit || 60000)) return
            if (!driver.doneAt) driver.check(false, s.name + " timed out")
            try { if (s.after) s.after() } catch (e) { driver.check(false, s.name + " exception " + e) }
            driver.next()
        }
    }
}
