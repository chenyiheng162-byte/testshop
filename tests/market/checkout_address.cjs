// Exercise the actual order button with a local recorder in place of User.
const fs = require('node:fs')
const assert = require('node:assert/strict')
const page = fs.readFileSync('qml/pages/OrderCheckoutPage.qml', 'utf8')
const body = page.match(/onClicked:\s*\{([\s\S]*?)\n\s*\}\s*\}\s*\}\s*\}\s*$/)
assert.ok(body, 'Order button handler is missing')
const place = new Function('User','messageBox','qsTr',body[1])
const calls = []
const user = {createOrder(value) { calls.push(JSON.parse(value)); return true }}
place(user, {open() {}}, value => value)
assert.equal(calls.length, 1)
assert.deepEqual(Object.keys(calls[0]), [], 'Checkout must not supply an address the buyer never entered')
assert.match(page, /no delivery address/i)
assert.match(page, /shipping charges are not included/i)
assert.ok(page.indexOf('no delivery address') < page.indexOf('Place order'))
