// node tests/market/inventory_bindings.cjs
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const qml = file => fs.readFileSync('qml/' + file + '.qml', 'utf8')
    .replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, '')
const table = qml('components/InventoryTable')
const store = qml('pages/subpages/StorePage')
assert.equal(/\bUser\s*\.\s*(?:inventory|getInventory|productsCount)\b/.test(table + store), false, 'Avoid synchronous inventory reads')
const model = table.match(/model:\s*InventoryModel\s*\{([^}]*)\}/)
assert.ok(model, 'The inventory list needs a live model')
const filter = model[1].match(/showOutOfStock:\s*([^;\n]+)/)
assert.ok(filter, 'Connect the stock filter to the model')
for (const checked of [false, true]) {
    const value = vm.runInNewContext(filter[1], {showOutOfStockProductsBox: {checked}})
    assert.equal(value, checked)
}
// The overview count should come from that same model, including hidden rows.
assert.match(store, /text:\s*inventoryTable\.productsCount\b/)
assert.match(table, /property\s+\w+\s+productsCount:\s*inventoryModel\.productsCount\b/)

assert.match(table, /Component\.onCompleted:\s*(?:table\.)?refreshInventory\(\)/)
for (const signal of ['onInventoryChanged', 'onUserChanged']) {
    assert.ok(new RegExp(signal + '[^}]*table\\.refreshInventory\\(\\)').test(table), signal)
}
const refresh = table.match(/function\s+refreshInventory\(\)\s*\{[^}]*\}/)
assert.ok(refresh)
const User = {logged: true, id: 'A', getId() { assert.ok(this.logged); return this.id }}
let reloads = 0
const inventoryModel = {sellerId: '', reload() { reloads++ }}
const context = {User, inventoryModel, pageVisible: true, refreshPending: false}
const run = vm.runInNewContext('(' + refresh[0] + ')', context)
run()
assert.equal(inventoryModel.sellerId, 'A')
run()
assert.equal(reloads, 1, 'An inventory change should reload the same seller')
User.id = 'B'
run()
assert.equal(inventoryModel.sellerId, 'B')
User.logged = false
run()
assert.equal(inventoryModel.sellerId, '')
assert.equal(reloads, 1, 'Changing seller already resets the model')

// A previous StorePage can still be in the stack when a new one receives a change.
assert.match(store, /pageVisible:\s*sellerHub\.visible/)
const onVisible = table.match(/onPageVisibleChanged:\s*([^\n]+)/)
assert.ok(onVisible)
User.logged = true
context.pageVisible = false
run()
assert.equal(inventoryModel.sellerId, '')
assert.equal(context.refreshPending, true)
context.pageVisible = true
context.refreshInventory = run
vm.runInNewContext(onVisible[1], context)
assert.equal(inventoryModel.sellerId, 'B')
assert.equal(context.refreshPending, false)
