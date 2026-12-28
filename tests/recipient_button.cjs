// Run with node tests/recipient_button.cjs from the project root.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const qml = require('node:fs').readFileSync('qml/pages/subpages/WalletPage.qml', 'utf8')
const button = qml.split('id: addRecipientButton')[1].split('id: sendButton')[0]
const height = new vm.Script(button.match(/height: (.+)/)[1])
for (const contentHeight of [16, 24, 32]) {
    assert.equal(height.runInNewContext({contentItem: {contentHeight}}), contentHeight + 30)
}
const rows = [{}]
vm.runInNewContext(button.match(/onClicked: \{([\s\S]*?)\n\s*\}/)[1], {
    recipientModel: {append(row) { rows.push(row) }}
})
assert.equal(rows.length, 2)
console.log('PASS recipient button height and click handler')
