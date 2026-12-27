// Check the QML expressions with sample geometry. Qt still handles layout and focus.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const read = file => require('node:fs').readFileSync('qml/' + file + '.qml', 'utf8')
const profile = read('pages/ProfilePage').split('id: userInfoTabItem')[1]
const box = read('components/MessageBox')
const wallet = read('pages/subpages/WalletPage').split('id: walletPasswordSendPrompt')[1]
const scroll = box.split('id: messageBoxTextScrollView')[1].split('TextArea {')[0]

const tests = {
    profile() {
        const height = new vm.Script(profile.match(/contentHeight: (.+)/)[1])
        const userInfoTabItemColumn = {implicitHeight: 170, anchors: {margins: 15}}
        assert.equal(height.runInNewContext({userInfoTabItemColumn}), 200)
        userInfoTabItemColumn.implicitHeight = 280
        assert.equal(height.runInNewContext({userInfoTabItemColumn}), 310)
    },
    message() {
        const height = new vm.Script(scroll.match(/height: (.+)/)[1])
        for (const edits of [0, 75]) {
            const y = 50
            const buttonsRow = {y: 190}
            const textEditsColumn = {implicitHeight: edits, anchors: {topMargin: 10}}
            const viewport = height.runInNewContext({y, buttonsRow, textEditsColumn, messageBoxTextArea: {height: 500}})
            assert.ok(viewport > 0 && y + viewport + 10 + edits <= buttonsRow.y)
        }
    },
    close() {
        const context = vm.createContext({
            error_edit: {text: 'Try again'}, password_edit: {text: 'sample'},
            messageBoxWindow: {hide() { this.hidden = true }}
        })
        vm.runInContext(wallet.match(/onCloseCallback = function\(\) \{[^}]*\}/)[0], context)
        assert.ok(/onClosing:[^}]*messageBox\.close\(\)/.test(box))
        assert.doesNotMatch(wallet, /onCloseCallback\(\)/)
        vm.runInContext(box.match(/onClosed: \{([^}]*)\}/)[1], context)
        assert.equal(context.error_edit.text, '')
        assert.equal(context.password_edit.text, '')
        assert.equal(context.messageBoxWindow.hidden, true)
    }
}
for (const [name, test] of Object.entries(tests)) {
    try { test(); console.log('PASS', name) }
    catch (error) { console.error('FAIL', name, error.message); process.exitCode = 1 }
}
