// Exercise the result label binding with no pagination on the scrolling views.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const qml = fs.readFileSync('qml/pages/CatalogPage.qml', 'utf8')
const binding = qml.match(/id: pageResultsDisplay\s+text: (.*)/)[1]

function qsTr(text) {
    return {
        arg(value) { return qsTr(text.replace(/%\d+/, String(value))) },
        toString() { return text }
    }
}
for (const count of [0, 1, 3]) {
    const label = vm.runInNewContext(binding, {
        qsTr, catalogStack: {pages: {}}, catalogPage: {model: {count}}
    })
    assert.equal(String(label), 'Results: ' + count)
}
console.log('Catalog result counts passed')
