// Run the table bindings and selection handlers without a wallet or a daemon.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const qml = require('node:fs').readFileSync('qml/components/InventoryTable.qml', 'utf8')
const rows = [0, 2, 0, 3, 1].map((quantity, i) => ({quantity, key: 'k' + i}))
const buttons = rows.map(row => ({checked: false, listingKey: row.key}))
const table = vm.createContext({
    showOutOfStockProductsBox: {checked: true},
    User: {
        inventory: rows,
        getInventory() { assert.fail('Toggling the filter read the inventory again') },
        delistProducts(keys) { this.removed = Array.from(keys) }
    },
    listView: {count: rows.length, itemAtIndex(i) {
        return {...buttons[i], children: [null, {children: [buttons[i], null, {text: 'item'}]}]}
    }},
    childGroup: {buttons}, Enum: {Sorting: {SortByAvailability: 1}}
})
const list = qml.split('id: listView')[1].split('delegate: Rectangle')[0]
vm.runInContext(list.slice(list.indexOf('function '), list.indexOf('model: ')).split('readonly property')[0], table)
Object.assign(table.listView, table)
const count = new vm.Script('(function() {' + qml.match(/function getSelectionCount\(\) \{(.+)\}/)[1] + '})()')
for (const indices of [[], [4], [1, 3], [0, 1, 2, 3, 4]]) {
    buttons.forEach((button, i) => button.checked = indices.includes(i))
    assert.equal(count.runInContext(table), indices.length)
    table.removeSelectedItems()
    assert.deepEqual(table.User.removed, indices.map(i => rows[i].key))
}

const source = list.match(/readonly property var inventoryItems: (.+)/)
const items = new vm.Script(source ? source[1] : 'undefined')
const model = new vm.Script(list.match(/model: (.+)/)[1])
function visible(showAll) {
    table.showOutOfStockProductsBox.checked = showAll
    return Array.from(model.runInContext(table), item => item.key)
}
table.inventoryItems = items.runInContext(table)
assert.deepEqual(visible(true), rows.map(item => item.key))
assert.deepEqual(visible(false), ['k1', 'k3', 'k4'])
// Replace the property value as inventoryChanged would after an edit, removal and addition.
table.User.inventory = [{key: 'k1', quantity: 0}, rows[4], {key: 'new', quantity: 2}]
table.inventoryItems = items.runInContext(table)
assert.deepEqual(visible(false), ['k4', 'new'])
assert.deepEqual(visible(true), ['k1', 'k4', 'new'])
console.log('PASS inventory filter, selection count and delisting keys')

const save = qml.match(/onAccepted: (.+)/)
assert.ok(save)
let saves = 0
for (const [readOnly, text] of [[true, "7"], [false, ""], [false, "0"]]) {
    vm.runInNewContext(save[1], {readOnly, text, saveQuantityButton: {clicked() { ++saves }}})
}
assert.equal(saves, 1)
const store = require('node:fs').readFileSync('qml/pages/subpages/StorePage.qml', 'utf8')
const prompt = store.split('id: removeProductsMessageBox')[1]
const targets = []
const context = vm.createContext({
    visible: false, pendingKey: null, open() { context.visible = true }, close() { context.visible = false },
    User: {delistProduct(key) { targets.push(key) }},
    inventoryTable: {removeSelectedItems() { targets.push("checked") }}
})
vm.runInContext(prompt.match(/function confirmRemoval\(key\) \{[^}]*\}/)[0], context)
const yes = vm.runInContext('(' + prompt.match(/buttonAt\(1\).onClickedCallback = (function\(\) \{[^}]*\})/)[1] + ')', context)
context.confirmRemoval("k2")
context.close()
yes()
assert.deepEqual(targets, [])
context.confirmRemoval("k4")
yes()
context.confirmRemoval(null)
yes()
assert.deepEqual(targets, ["k4", "checked"])
