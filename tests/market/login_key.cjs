// Check both login buttons' handling of a missing local message key.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const qml = fs.readFileSync('qml/pages/MainPage.qml', 'utf8').split('id: loginButton')[1]
const activate = qml.match(/function activate\(\)\s*{([\s\S]*?)\n\s*}\s*onClicked:/)[1]
for (const currentIndex of [0, 1]) {
    const messageBox = { open() { this.opened = true } }
    const unavailable = () => 202
    const context = {
        messageBox, walletRestoreStack: {currentIndex}, qsTr: x => x,
        Enum: { LoginError: {Ok:0, MessageKeyUnavailable:202} },
        Wallet: {isOpened:() => false}, User: {},
        walletFileField: {text:'fixture'}, walletPasswordRestoreField: {text:''},
        seedInput: {text:'fixture'}, walletRestoreHeightField: {text:'0'},
        Backend: {loginWithMnemonic:unavailable, loginWithWalletFile:unavailable}
    }
    vm.runInNewContext('(function(){' + activate + '})()', context)
    assert(messageBox.opened)
    assert.match(messageBox.text, /message key/i)
}
