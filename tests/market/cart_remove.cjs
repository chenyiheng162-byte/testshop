// Exercise the page's remove action without loading Qt.
const fs = require('node:fs')
const assert = require('node:assert/strict')
const source = fs.readFileSync('qml/pages/CartPage.qml', 'utf8')
const match = source.match(/function removeUnits\(key, units\) \{([\s\S]*?)\n    \}/)
assert.ok(match, 'Cart page has no removal action')
const remove = new Function('User', 'messageBox', 'qsTr', 'key', 'units', match[1])
for (const ok of [true, false]) {
    for (const units of [1, 4]) {
        const calls = []
        const user = {removeFromCart(key, n) { calls.push([key, n]); return ok }}
        const message = {open() { this.opened = true }}
        remove(user, message, value => value, 'tea', units)
        assert.deepEqual(calls, [['tea', units]])
        assert.equal(!!message.opened, !ok)
        if (!ok) assert.match(message.text, /cart/)
    }
}
assert.match(source, /model: User.logged \? User.cartItems : \[\]/)
assert.match(source, /cartPage.removeUnits\(modelData.key, 1\)/)
assert.match(source, /cartPage.removeUnits\(modelData.key, modelData.quantity\)/)
