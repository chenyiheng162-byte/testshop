// Run from the repository root with node tests/market/confirm_delist.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const table = fs.readFileSync('qml/components/InventoryTable.qml', 'utf8')
const page = fs.readFileSync('qml/pages/subpages/StorePage.qml', 'utf8')
const row = table.slice(table.indexOf('id: removeButton')).match(/onClicked: (.+)/)[1]
const bulk = page.match(/if\(inventoryTable.getSelectionCount\(\) <= 0\) return;\s*(.+)/)[1]
const prompt = page.slice(page.indexOf('id: removeProductsMessageBox'))
const buttons = [{}, {}]
const events = []
const modelData = {key: 'first'}
const context = vm.createContext({
    modelData, visible: false, pendingKey: null, buttonAt: i => buttons[i],
    open() { context.visible = true; events.push('open') },
    close() { context.visible = false },
    User: {delistProduct: key => events.push(key)},
    inventoryTable: {removeSelectedItems: () => events.push('selection')},
    table: {removalRequested(listingKey) {
        context.listingKey = listingKey
        vm.runInContext(page.match(/onRemovalRequested: (.+)/)[1], context)
    }}
})
context.removeProductsMessageBox = context
const confirm = prompt.match(/function confirmRemoval\(key\) \{[\s\S]*?\n\s*\}/)
if (confirm) vm.runInContext(confirm[0], context)
vm.runInContext(prompt.match(/Component.onCompleted: \{([\s\S]*?)\n {24}\}/)[1], context)

vm.runInContext(row, context)
assert.deepEqual(events, ['open'], 'row removed before confirmation')
buttons[0].onClickedCallback()
assert.equal(context.visible, false)
assert.deepEqual(events, ['open'])
vm.runInContext(row, context)
modelData.key = 'replacement'
buttons[1].onClickedCallback()
assert.deepEqual(events, ['open', 'open', 'first'])
assert.equal(context.visible, false)
vm.runInContext(row, context)
context.close()
vm.runInContext(bulk, context)
buttons[1].onClickedCallback()
assert.deepEqual(events, ['open', 'open', 'first', 'open', 'open', 'selection'])
