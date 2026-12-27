// Run from the repository root with node tests/market/inventory_bindings.cjs.
// Evaluate the real QML expressions without a Qt build or a running daemon.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const read = file => fs.readFileSync(file, 'utf8')
const table = read('qml/components/InventoryTable.qml').replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, '')
const model = table.match(/\bmodel:\s*([^\n]+)/)[1].trim()
const User = {
    logged: false, id: '',
    getId() { assert.ok(this.logged); return this.id },
    getInventory() { throw new Error('Synchronous inventory read in the ListView binding') },
    get inventory() { return this.getInventory() }
}
const context = {User, showOutOfStockProductsBox: {checked: true}, table: {pageVisible: true}}
if (model !== 'ListingsModel {') {
    assert.match(read('src/gui/user_manager.cpp'), /UserManager::getInventory\([\s\S]*?client->get\(/)
    vm.runInNewContext(model, context)
    assert.fail('Missing background listings model')
}
const body = table.match(/model:\s*ListingsModel\s*\{([^}]+)\}/)[1]
const evaluate = name => vm.runInNewContext(body.match(new RegExp('\\b' + name + ':\\s*([^\\n]+)'))[1], context)
for (const logged of [false, true]) {
    User.logged = logged
    for (const id of ['', 'alice', 'bob']) {
        User.id = id
        // active must not depend on sellerId, which shares queryChanged with active.
        assert.equal(evaluate('sellerId'), logged ? id : '')
        for (const visible of [false, true]) {
            context.table.pageVisible = visible
            assert.equal(evaluate('active'), visible && logged && id !== '')
        }
    }
}
for (const checked of [false, true]) {
    context.showOutOfStockProductsBox.checked = checked
    assert.equal(evaluate('inStockOnly'), !checked)
}
assert.equal(evaluate('hideIllicit'), false) // sellers can still manage every listing
assert.match(table, /onInventoryChanged\(\)\s*\{\s*inventoryModel\.refresh\(\)/)
assert.match(read('qml/pages/subpages/StorePage.qml'), /pageVisible:\s*sellerHub.visible/)
const cpp = read('src/gui/listings_model.cpp')
assert.match(cpp, /sellerId\.isEmpty\(\)[\s\S]*?search_term = \?1 AND content = 'listing'[\s\S]*?sellerId\.toUtf8\(\)/)
assert.match(cpp, /if\(!sellerId\.isEmpty\(\) && row\.listing\["seller_id"\]\.toString\(\) != sellerId\) return;/)
assert.match(cpp, /if\(inStockOnly && row\.listing\["quantity"\]\.toInt\(\) < 1\) return;/)
