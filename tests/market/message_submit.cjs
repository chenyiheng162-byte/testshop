// Exercise the Send button and dialog acceptance without a Qt process.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const dialog = fs.readFileSync('qml/pages/ProfilePage.qml', 'utf8').split('id: messageDialog')[1]
const onReply = dialog.match(/function onMessageSubmitted\(ok\) \{([\s\S]*?)\n                }/)[1]
const onSend = dialog.split('text: "Send"')[1].match(/onClicked: \{([\s\S]*?)\n                        }/)[1]

function send(text, confirmed, queued = true, closed = false) {
    let accepted = false, calls = 0, notice = false
    const messageTextArea = {text, byteCount: Buffer.byteLength(text), maximumBytes: 470}
    const context = vm.createContext({
        messageTextArea, qsTr: text => text, userModel: {monero_address: 'seller', public_key: 'test'},
        User: {sendMessage() { ++calls; return queued }},
        messageBox: {open() { notice = true }},
        messageDialog: {pending: false, accept() { accepted = true }}
    })
    vm.runInContext('(function(){' + onSend + '})()', context)
    assert.equal(accepted, false)
    assert.equal(messageTextArea.text, text)
    if (context.messageDialog.pending) {
        assert.equal(notice, false)
        if (closed) {
            const onClosed = dialog.match(/onClosed: ([^\n]+)/)[1]
            vm.runInContext('with(messageDialog) { ' + onClosed + ' }', context)
            messageTextArea.text = 'new draft'
        }
        context.ok = confirmed
        vm.runInContext('(function(){' + onReply + '})()', context)
    }
    return {accepted, calls, notice, text:messageTextArea.text}
}
const text = 'Is this in stock?'
assert.deepEqual(send(text, false), {accepted:false, calls:1, notice:true, text})
assert.deepEqual(send(text, true), {accepted:true, calls:1, notice:false, text:''})
assert.deepEqual(send(text, false, false), {accepted:false, calls:1, notice:true, text})
const long = '茶'.repeat(157)
assert.deepEqual(send(long, false), {accepted:false, calls:0, notice:true, text:long})
assert.deepEqual(send(text, true, true, true), {accepted:false, calls:1, notice:false, text:'new draft'})
