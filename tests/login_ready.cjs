// Exercise both Enter shortcuts through the same handler used by the button.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const page = require('node:fs').readFileSync('qml/pages/MainPage.qml', 'utf8')
const button = page.split('id: loginButton')[1].split('id: newUserButton')[0]
const enabled = button.match(/^\s*enabled: (.+)/m)?.[1] || 'true'
const activate = button.match(/^([ \t]*)function activate\(\) (\{[\s\S]*?^\1\})/m)[2]
const calls = []
const field = {text: 'input'}
const ctx = vm.createContext({
    DaemonManager: {daemonConnected: false}, Wallet: {isOpened: () => false}, User: {},
    walletRestoreStack: {}, walletFileField: field, walletPasswordRestoreField: field,
    seedInput: field, walletRestoreHeightField: field, Enum: {LoginError: {Ok: 0}},
    Backend: {loginWithWalletFile() { calls.push('file'); return 0 },
              loginWithMnemonic() { calls.push('seed'); return 0 }},
    settingsDialog: {save() {}}, rememberWalletCheckBox: {}, syncDelayTimer: {start() {}},
    pageStack: {pushPage() {}}, StackView: {}, navBar: {}
})
const submit = vm.runInContext('(() => ' + activate + ')', ctx)
for (const connected of [false, true, false]) {
    ctx.DaemonManager.daemonConnected = connected
    ctx.enabled = vm.runInContext(enabled, ctx)
    calls.length = 0
    for (const index of [0, 1]) {
        ctx.walletRestoreStack.currentIndex = index
        submit()
    }
    assert.deepEqual(calls, connected ? ['file', 'seed'] : [], 'keyboard login waits for verified IPC')
    assert.equal(ctx.enabled, connected)
}
console.log('PASS login readiness for click, Enter and reconnect')
