// Runs a list of steps in the real window. Each step: {name, start(), done(), settle, limit}
import QtQuick 2.12
import QtQuick.Controls 2.12

Item {
    id: driver
    property var steps: []
    property int index: -1
    property int started: 0
    property int doneAt: -1
    property var events: ({})
    readonly property string kind: Bench.env("NS_KIND")
    readonly property string work: Bench.env("NS_WORK")
    readonly property string password: "benchpassword1"

    Connections {
        target: Backend
        ignoreUnknownSignals: true
        function onFileLoginFinished(owner, loginError, messageCount) { if (owner === driver) driver.events.login = loginError }
        function onGenerationFinished(owner, walletError, path, seedWords) { if (owner === driver) driver.events.generated = walletError }
        function onRegistrationFinished(owner, registerResult) { if (owner === driver) driver.events.registered = registerResult }
    }
    Connections {
        target: User
        ignoreUnknownSignals: true
        function onListingSubmitted(ok, imageError) { driver.events.listed = ok; Bench.log("reply listing ok=" + ok + " after_ms=" + (Bench.now() - driver.started)) }
        function onMessageSubmitted(ok) { driver.events.sent = ok; Bench.log("reply message ok=" + ok + " after_ms=" + (Bench.now() - driver.started)) }
    }

    // row counts of every list, grid and repeater under an item, and the longest conversation
    function walk(item, out, depth) {
        if (!item || depth > 40) return out
        const type = String(item)
        if (/ListView|GridView|Repeater/.test(type) && item.count !== undefined)
            out.views.push(type.split("(")[0].split("_QML")[0] + ":" + item.count)
        if (item.messages_model !== undefined && item.messages_model) out.messages = Math.max(out.messages, item.messages_model.length)
        if (item.conversation !== undefined && item.conversation) out.messages = Math.max(out.messages, item.conversation.length)
        const kids = item.children || []
        for (let i = 0; i < kids.length; i++) walk(kids[i], out, depth + 1)
        if (item.contentItem && kids.length === 0) walk(item.contentItem, out, depth + 1)
        return out
    }
    function page() { return walk(pageStack.currentItem, {views: [], messages: 0}, 0) }
    function has(type, count) { return page().views.indexOf("QQuick" + type + ":" + count) >= 0 }

    function next() {
        index++
        if (index >= steps.length) { Bench.log("end"); Bench.quit(); return }
        const s = steps[index]
        doneAt = -1
        Bench.begin()
        started = Bench.now()
        try { s.start() } catch (e) { Bench.log("exception " + s.name + ": " + e) }
    }
    Timer {
        interval: 50; repeat: true; running: true
        onTriggered: {
            if (driver.index < 0) { if (Bench.now() > 6000) driver.next(); return }
            const s = driver.steps[driver.index]
            const took = Bench.now() - driver.started
            let ok = false
            try { ok = !!s.done() } catch (e) { Bench.log("exception " + s.name + ": " + e) }
            if (ok && driver.doneAt < 0) driver.doneAt = took
            const settled = driver.doneAt >= 0 && took >= driver.doneAt + (s.settle === undefined ? 1500 : s.settle)
            if (!settled && took < (s.limit || 60000)) return
            if (!s.quiet) {
                const p = driver.page()
                Bench.log("step " + JSON.stringify({name: s.name, stall_ms: Bench.stall(), done_ms: driver.doneAt, ok: driver.doneAt >= 0, views: p.views.join(" "), messages: p.messages}))
            }
            driver.next()
        }
    }
}
