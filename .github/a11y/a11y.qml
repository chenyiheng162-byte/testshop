// Test only: takes one JavaScript expression at a time from $NS_WORK/cmd.json and writes the result back.
import QtQuick 2.12
import QtQuick.Controls 2.12

Item {
    id: driver
    readonly property string work: Bench.env("NS_WORK")
    property int last: 0
    property var made: null
    property var model: null
    // main loads listings in the background now, so the test keeps its own model of all of them
    function listings() {
        if (!model) model = Qt.createQmlObject('import neroshop.ListingsModel 1.0; ListingsModel { hideNsfw: false; hideIllicit: false }', driver)
        const out = []
        for (let i = 0; i < model.count; i++) out.push(model.get(i))
        return out
    }
    Timer {
        interval: 100; repeat: true; running: true
        onTriggered: {
            const t = Bench.read(driver.work + "/cmd.json")
            if (!t) return
            let c; try { c = JSON.parse(t) } catch (e) { return }
            if (c.id <= driver.last) return
            driver.last = c.id
            let out
            try { out = {id: c.id, ok: true, value: driver.run(c.code)} } catch (e) { out = {id: c.id, ok: false, value: String(e)} }
            Bench.write(driver.work + "/ack.json", JSON.stringify(out))
        }
    }
    function run(code) { return eval(code) }
    // the footer polls the wallet every millisecond, which leaves little time to answer AT-SPI calls
    function calm() {
        const t = find(mainWindow.footer, /QQmlTimer/).filter(function(x) { return x.interval < 100 })
        for (let i = 0; i < t.length; i++) t[i].interval = 1000
        return t.length
    }
    // every object under o (visual children, declared objects, contentItem) whose type name matches
    function find(o, re, out, seen) {
        out = out || []; seen = seen || []
        if (!o || seen.indexOf(o) >= 0 || seen.length > 4000) return out
        seen.push(o)
        if (re.test(String(o))) out.push(o)
        const lists = [o.children, o.data, o.contentChildren]
        for (let l = 0; l < lists.length; l++) { const a = lists[l]; if (a) for (let i = 0; i < a.length; i++) find(a[i], re, out, seen) }
        if (o.contentItem) find(o.contentItem, re, out, seen)
        return out
    }
    function mainStack() { return find(pageStack.get(0), /StackLayout/).filter(function(s) { return s.count === 3 })[0] }
    function reset() {
        if (settingsDialog.visible) settingsDialog.close()
        if (messageBox.visible) messageBox.close()
        const popups = find(pageStack.currentItem, /ProductDialog|^QQuickDialog|^QQuickPopup/)
        for (let i = 0; i < popups.length; i++) if (popups[i].visible && popups[i].close) popups[i].close()
        if (pageStack.depth > 1) pageStack.pop(null, StackView.Immediate)
        pageStack.lastPushedSource = ""
        if (navBar.uncheckAllButtons) navBar.uncheckAllButtons()
        const r = find(pageStack.get(0), /StackLayout/).filter(function(s) { return s.count === 4 })[0]
        if (r) r.currentIndex = 0
    }
    function open(url, props) {
        reset()
        if (props) pageStack.pushPageWithProperties(url, props, StackView.Immediate)
        else pageStack.pushPage(url, StackView.Immediate)
        pageStack.currentItem.forceActiveFocus()
    }
    function focusInfo() {
        const f = mainWindow.activeFocusItem
        return f ? [String(f).split("(")[0].split("_QML")[0], f.Accessible.ignored ? "(ignored)" : String(f.Accessible.name)] : null
    }
    // tall enough that nothing a page holds is scrolled out of the accessibility tree
    function tall() { mainWindow.height = 2200; return mainWindow.height }
    function state() {
        const p = pageStack.currentItem
        const restore = find(pageStack.get(0), /StackLayout/).filter(function(s) { return s.count === 4 })[0]
        const dialogs = find(p, /ProductDialog|^QQuickDialog|^QQuickPopup|^QQuickMenu|FileDialog/).filter(function(d) { return d.visible }).map(function(d) { return String(d).split("(")[0] })
        const tabs = find(p, /TabBar/).map(function(t) { return t.currentIndex })
        const combos = find(p, /ComboBox/).map(function(c) { return c.currentIndex })
        return {depth: pageStack.depth, page: String(p).split("(")[0].split("_QML")[0], source: pageStack.depth > 1 ? String(pageStack.lastPushedSource) : "",
                main: mainStack() ? mainStack().currentIndex : -1, restore: restore ? restore.currentIndex : -1,
                settings: settingsDialog.visible, settingsIndex: settingsDialog.currentIndex, message: messageBox.visible,
                dialogs: dialogs, tabs: tabs, combos: combos, cart: User.logged ? User.cartQuantity : 0, logged: User.logged}
    }
}
