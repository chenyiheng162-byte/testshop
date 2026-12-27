const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const read = name => fs.readFileSync('qml/' + name + '.qml', 'utf8')
const inventory = read('pages/ProfilePage').match(/property var listingsModel:\s*(.+)/)[1]

for (const hideNsfwProducts of [false, true]) {
    for (const hideIllicitProducts of [false, true]) {
        const settingsDialog = {hideNsfwProducts, hideIllicitProducts}
        const filters = [hideNsfwProducts, hideIllicitProducts]
        for (const file of ['components/SearchBar', 'pages/CatalogPage']) {
            const model = read(file).match(/model: ListingsModel\s*{([^}]+)}/)[1]
            const actual = ['hideNsfw', 'hideIllicit'].map(name => {
                const binding = model.match(new RegExp(name + ': (.+)'))[1]
                return vm.runInNewContext(binding, {settingsDialog})
            })
            assert.deepEqual(actual, filters, file)
        }
        for (const productModel of [null, {seller_id:'shop'}]) {
            const args = vm.runInNewContext(inventory, {
                settingsDialog, productModel, messagesModel:{sender_id:'sender'},
                Backend:{getInventory: (...args) => args}
            })
            assert.deepEqual(args, [productModel ? 'shop' : 'sender', ...filters])
        }
    }
}
