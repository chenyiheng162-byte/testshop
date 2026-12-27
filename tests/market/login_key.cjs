// Both asynchronous login paths must report a missing local message key after the reply.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const qml = fs.readFileSync('qml/pages/MainPage.qml', 'utf8')
for (const name of ['File', 'Seed']) {
    const messageBox = { open() { this.opened = true } }
    const done = qml.match(new RegExp('^([ \\t]*)function finish' + name + 'Login\\([^)]*\\)\\s*\\{[\\s\\S]*?^\\1\\}', 'm'))
    assert.ok(done)
    const context = {
        messageBox, qsTr: x => x,
        Enum: { LoginError: {Ok:0, MessageKeyUnavailable:202} }
    }
    vm.runInNewContext('(' + done[0] + ')(202)', context)
    assert(messageBox.opened)
    assert.match(messageBox.text, /message key/i)
}
