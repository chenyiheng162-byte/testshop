// Run from the repository root with node tests/market/empty_category.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const home = fs.readFileSync('qml/pages/HomePage.qml', 'utf8')
const tile = home.slice(home.indexOf('id: categoryRepeater'))
const click = tile.match(/onClicked: \{([\s\S]*?)\n\s*\}\s*cursorShape:/)[1]

const events = []
let count = 0
const context = {
    modelData: {id: 17}, StackView: {Immediate: 0}, qsTr: text => text,
    Backend: {getCategoryProductCount(id) { assert.equal(id, 17); return count }},
    toast: {showNotification: text => events.push(text)},
    navBar: {uncheckAllButtons: () => events.push('clear')},
    pageStack: {pushPageWithProperties: (url, props) => events.push(url, props.categoryId)}
}
const activate = vm.runInNewContext('(function() {' + click + '})', context)
activate()
assert.deepEqual(events, ['No listings in this category'])
// A peer may have supplied a listing since the tile was created.
events.length = 0
count = 1
activate()
assert.deepEqual(events, ['clear', 'qrc:/qml/pages/CatalogPage.qml', 17])
