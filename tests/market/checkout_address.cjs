// Run the checkout button's JavaScript without placing a real order.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const page = fs.readFileSync('qml/pages/OrderCheckoutPage.qml', 'utf8')
const button = page.indexOf('Place order')
assert.ok(button >= 0, 'Place order button is missing')
const handler = page.slice(button).match(/^([ \t]*)onClicked:\s*\{([\s\S]*?)^\1\}/m)
assert.ok(handler, 'Place order click handler is missing')

const orders = []
const User = { createOrder(json) { orders.push(JSON.parse(json)) } }
vm.runInNewContext(handler[2], { User, checkoutPage: {} })
assert.deepEqual(orders, [{}], 'Checkout must not invent a shipping address')
assert.match(page.slice(0, button), /no delivery address/i)
assert.match(page.slice(0, button), /shipping charges are not included/i)
