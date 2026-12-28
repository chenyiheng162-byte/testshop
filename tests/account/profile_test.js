// Run the QML button handlers with a fake backend. No Qt engine required.
const fs = require('fs')
const read = path => fs.readFileSync(__dirname + '/../../qml/pages/' + path + '.qml', 'utf8')
const profile = read('ProfilePage')
let failures = 0
function check(ok, label) {
    if (!ok) { console.error('FAIL', label); failures++ }
}
const qsTr = s => s
const userModel = {monero_address: 'seller'}
const commentTextArea = {text: 'my review'}
const rateButtonGroup = {checkedButton: {buttonValue: 1}}
let ratingsModel = []
const Backend = {
    getSellerRatings: id => id === 'seller' ? [1] : []
}
// The fake seller must not hide a method that QML cannot call.
const header = fs.readFileSync(__dirname + '/../../src/gui/listings_model.hpp', 'utf8')
const model = header.split('class SellerProfile :')[1].split('\n};')[0]
const api = model.split('public:')[1].split(/^\s*(?:signals|private|protected)\s*:/m)[0]
check(/^\s*Q_INVOKABLE\s+void\s+reload\(\);/m.test(api), 'SellerProfile.reload must be public and invokable')
const seller = {reload() { ratingsModel = Backend.getSellerRatings(userModel.monero_address) }}
const User = {rateSeller: () => false}
const messageBox = {open() { this.opened = true }}
const rateDialog = {accept() { this.closed = true; accepted() }}
function handler(start) {
    const i = profile.indexOf('{', start)
    let depth = 1, j = i + 1
    while (depth && j < profile.length) {
        if (profile[j] === '{') depth++
        if (profile[j++] === '}') depth--
    }
    return eval('(() => ' + profile.slice(i, j) + ')')
}
const accepted = handler(profile.indexOf('onAccepted:'))
const submit = handler(profile.indexOf('onClicked:', profile.indexOf('text: "Rate"')))
submit()
check(commentTextArea.text === 'my review' && rateButtonGroup.checkedButton &&
      !rateDialog.closed && messageBox.opened, 'keep a failed review open')
User.rateSeller = () => true
submit()
check(rateDialog.closed && !commentTextArea.text && ratingsModel.length === 1, 'refresh after saving')
process.exitCode = failures ? 1 : 0
