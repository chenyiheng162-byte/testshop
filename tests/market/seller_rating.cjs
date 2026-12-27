// Run from the repository root with node tests/market/seller_rating.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const manager = fs.readFileSync('src/gui/user_manager.cpp', 'utf8')
const method = manager.split('::rateSeller(')[1].split('\n}')[0]
assert.equal(method.includes('_user->rate_seller('), false, 'rating click still calls the blocking network method')
assert.equal((method.match(/ListingsLoader::instance\(\)->submit\(/g) || []).length, 2)
assert.match(method, /_user->get_id\(\) == request->rating.rater_id/)
const dialog = fs.readFileSync('qml/pages/ProfilePage.qml', 'utf8').split('id: rateDialog')[1].split('id: messageDialog')[0]
const send = dialog.match(/text: "Rate"[\s\S]*?onClicked: \{([\s\S]*?)\n                        \}/)[1]
const reply = dialog.match(/function onSellerRatingFinished\(ok\) \{([\s\S]*?)\n                \}/)[1]
const calls = []
let accepted = 0
const context = vm.createContext({
    rateDialog: {waiting: false, accept() { ++accepted }},
    User: {rating: false, rateSeller(...args) { calls.push(args); this.rating = true; return true }},
    userModel: {monero_address: 'shop'},
    rateButtonGroup: {checkedButton: {buttonValue: 1}},
    commentTextArea: {text: 'Good'}, messageBox: {open() {}}, qsTr: s => s
})
const click = () => vm.runInContext('(function(){' + send + '})()', context)
const finish = ok => vm.runInContext('(function(ok){' + reply + '})(' + ok + ')', context)
click()
click()
assert.deepEqual(calls, [['shop', 1, 'Good']])
assert.equal(accepted, 0)
finish(false)
assert.equal(accepted, 0)
assert.equal(context.commentTextArea.text, 'Good')
context.User.rating = false
click()
finish(true)
assert.equal(accepted, 1)
finish(true)
assert.equal(accepted, 1)
const core = fs.readFileSync('src/core/market/user.cpp', 'utf8').split('void User::rate_item(')[0]
assert.doesNotMatch(core, /client(?:->|\.)set\(/, 'the IPC daemon only implements put')
assert.match(core, /client\.put\(key, value, bytes\)/)
assert.match(dialog, /text: rateDialog.waiting \? qsTr\("Close"\) : qsTr\("Cancel"\)/)
assert.match(dialog, /Closing this dialog won't cancel it/)
console.log('Seller rating queue, failed reply, duplicate submission and acceptance passed')
