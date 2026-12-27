// Run from the repository root with node tests/market/stock_enter.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const table = fs.readFileSync('qml/components/InventoryTable.qml', 'utf8')
const field = table.slice(table.indexOf('id: quantityField'), table.indexOf('id: saveQuantityButton'))
    .replace(/\/\*[\s\S]*?\*\//g, '')
const button = table.slice(table.indexOf('id: saveQuantityButton'))
const save = button.match(/onClicked: \{([\s\S]*?)\n\s*\}\s*MouseArea/)[1]
const accepted = field.match(/onAccepted: (.+)/)?.[1] || ''
const writes = []
const editIcon = {activated: false}
const context = vm.createContext({
    editIcon, modelData: {key: 'book'}, get readOnly() { return !editIcon.activated },
    User: {setStockQuantity: (key, value) => writes.push([key, Number(value)])}
})
context.quantityField = context
vm.runInContext(field.match(/function adjustQuantity\(\) \{[\s\S]*?\n {28}\}/)[0], context)
context.saveQuantityButton = {clicked: vm.runInContext('(function() {' + save + '})', context)}
function enter(text) {
    context.text = text
    vm.runInContext(accepted, context)
}
enter('4')
assert.deepEqual(writes, [])
editIcon.activated = true
enter('')
assert.deepEqual(writes, [])
enter('3')
assert.deepEqual(writes, [['book', 3]])
assert.equal(editIcon.activated, false)
enter('3')
assert.equal(writes.length, 1)
editIcon.activated = true
enter('0')
assert.deepEqual(writes, [['book', 3], ['book', 0]])
assert.doesNotMatch(field, /onEditingFinished:/)
