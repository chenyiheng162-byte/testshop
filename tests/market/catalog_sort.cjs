// Run from the repository root with node tests/market/catalog_sort.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const page = fs.readFileSync('qml/pages/CatalogPage.qml', 'utf8')
const box = page.slice(page.indexOf('id: sortBox'))
const labels = JSON.parse(box.match(/model: (\[.*?\])/)[1])
const Sorting = {SortNone: 0, SortByMostRecent: 2, SortByOldest: 3,
    SortByAlphabeticalOrder: 4, SortByPriceLowest: 5, SortByPriceHighest: 6}
const settingsDialog = {lastUsedListingSorting: Sorting.SortNone}

function openCatalog() {
    const context = vm.createContext({
        Enum: {Sorting}, settingsDialog, catalogPage: {model: {sorting: Sorting.SortNone}},
        currentIndex: -1, find: label => labels.indexOf(label), font: {},
        indicator: {children: [{}, {}, {}]}, FontAwesome: {sort: 'sort'}, qsTr: text => text
    })
    const modes = box.match(/property var sortModes: (\[[^\]]+\])/)
    if (modes) context.sortModes = vm.runInContext(modes[1], context)
    const run = name => {
        const handler = box.split(name + ': {')[1].split('\n                    }')[0]
        vm.runInContext('(function() {' + handler + '})()', context)
    }
    run('Component.onCompleted')
    return {
        select(index) { context.currentIndex = index; run('onActivated') },
        state() { return [labels[context.currentIndex], context.catalogPage.model.sorting] }
    }
}

const first = openCatalog()
assert.deepEqual(first.state(), ['Default', Sorting.SortNone])
for (const [label, order] of [['Most Recent', 2], ['Name - A to Z', 4],
        ['Price - Low to High', 5], ['Price - High to Low', 6], ['Default', 3]]) {
    const catalog = openCatalog()
    catalog.select(labels.indexOf(label))
    assert.deepEqual(catalog.state(), [label, order])
    assert.deepEqual(openCatalog().state(), [label, order], 'new catalog forgot ' + label)
}
assert.deepEqual(first.state(), ['Default', Sorting.SortNone])
settingsDialog.lastUsedListingSorting = 999
assert.deepEqual(openCatalog().state(), ['Default', Sorting.SortNone])
