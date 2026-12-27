// Exercise the automatic sync and retry callbacks with a delayed connection.
const fs = require("node:fs")
const assert = require("node:assert/strict")
const vm = require("node:vm")
const page = fs.readFileSync("qml/pages/MainPage.qml", "utf8")
assert.ok(!page.includes("Wallet.nodeConnect("), "synchronous call remains: Wallet.nodeConnect(")
const settings = fs.readFileSync("qml/components/SettingsDialog.qml", "utf8")
const cpp = fs.readFileSync("src/gui/wallet_manager.cpp", "utf8")
const attempts = []
const context = vm.createContext({
    Wallet: {}, mainPage: {}, Backend: {startWalletSync: (...args) => attempts.push(args)},
    settingsDialog: {moneroNodeType: 1, moneroNodeAddress: "local", monerodPath: "example"},
    moneroDaemonSyncBar: {}, messageBox: {open() { this.shown = true }},
    syncDelayTimer: {count: 0, restart() { this.count++ }}
})
for (const name of ["startWalletSync", "finishWalletSync"]) {
    const fn = page.match(new RegExp("    function " + name + "\\([^)]*\\) \\{[\\s\\S]*?^    \\}", "m"))
    assert.ok(fn, name)
    vm.runInContext(fn[0], context)
}
context.startWalletSync()
assert.equal(attempts.length, 1)
assert.equal(attempts[0][1], true)
assert.equal(attempts[0][7], context.mainPage)
assert.equal(context.moneroDaemonSyncBar.title, undefined)
context.finishWalletSync(true, false, "local")
assert.equal(context.messageBox.shown, true)
context.finishWalletSync(false, false, "local")
assert.equal(context.syncDelayTimer.count, 1)
context.finishWalletSync(false, false, "old")
assert.equal(context.syncDelayTimer.count, 1)
context.finishWalletSync(false, true, "local")
assert.equal(context.moneroDaemonSyncBar.title, "local")
assert.equal(settings.match(/Backend\.startWalletSync\(/g).length, 2)
assert.doesNotMatch(page + settings, /Wallet\.(nodeConnect|daemonConnect)\(/)
assert.match(cpp, /ListingsLoader::instance\(\)->submit\(/)
assert.match(cpp, /target->sync == current/)
assert.ok(cpp.indexOf("previous->stop()") < cpp.indexOf("session->start()"))
