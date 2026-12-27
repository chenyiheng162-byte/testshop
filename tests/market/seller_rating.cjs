// Run from the repository root with node tests/market/seller_rating.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const page = fs.readFileSync('qml/pages/ProfilePage.qml', 'utf8')
const dialog = page.slice(page.indexOf('id: rateDialog'), page.indexOf('id: messageDialog'))
const button = dialog.split('text: "Rate"')[1].split('// background')[0]
const enabled = button.match(/enabled: (.+)/)?.[1] || 'true'
const click = button.match(/onClicked: \{([\s\S]*?)\}/)[1]
const accepted = dialog.match(/onAccepted: \{([\s\S]*?)\}\s*onRejected:/)[1]

const events = []
const commentTextArea = {text: ''}
const rateButtonGroup = {checkedButton: null}
const context = vm.createContext({
    commentTextArea, rateButtonGroup, userModel: {monero_address: 'shop'},
    User: {rateSeller: (...args) => events.push(args)},
    rateDialog: {accept() { events.push('close'); vm.runInContext(accepted, context) }}
})
function pressRate() {
    if (vm.runInContext(enabled, context)) vm.runInContext(click, context)
}
pressRate()
assert.deepEqual(events, [], 'Rate closed without a choice')
for (const score of [0, 1]) {
    rateButtonGroup.checkedButton = {buttonValue: score}
    for (const text of ['', '   ']) {
        commentTextArea.text = text
        pressRate()
        assert.deepEqual(events, [])
        assert.equal(rateButtonGroup.checkedButton.buttonValue, score)
    }
    commentTextArea.text = '  Review  '
    pressRate()
    assert.deepEqual(events, ['close', ['shop', score, '  Review  ']])
    assert.equal(commentTextArea.text, '')
    assert.equal(rateButtonGroup.checkedButton, null)
    events.length = 0
}
assert.match(dialog, /buttonValue: 0\s+text: qsTr\("Negative"\)/)
assert.match(dialog, /buttonValue: 1\s+text: qsTr\("Positive"\)/)
