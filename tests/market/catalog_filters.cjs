const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const read = name => fs.readFileSync('qml/' + name + '.qml', 'utf8')
const binding = (block, property, context) => {
    const value = block.match(new RegExp('^\\s*' + property + ':\\s*(.+)', 'm'))[1]
    return vm.runInNewContext(value, context)
}
const profile = read('pages/ProfilePage')
const profileModel = profile.match(/SellerProfile\s*{([^}]+)}/)[1]
const listings = profile.match(/model:\s*ListingsModel\s*{([^}]+)}/)[1]

for (const hideNsfwProducts of [false, true]) {
    for (const hideIllicitProducts of [false, true]) {
        const settingsDialog = {hideNsfwProducts, hideIllicitProducts}
        for (const file of ['components/SearchBar', 'pages/CatalogPage', 'pages/ProfilePage']) {
            const model = read(file).match(/model:\s*ListingsModel\s*{([^}]+)}/)[1]
            assert.equal(binding(model, 'hideNsfw', {settingsDialog}), hideNsfwProducts, file)
            assert.equal(binding(model, 'hideIllicit', {settingsDialog}), hideIllicitProducts, file)
        }
        for (const productModel of [null, {seller_id:'shop'}]) {
            const sellerId = binding(profileModel, 'sellerId', {
                productModel, messagesModel:{sender_id:'sender'}
            })
            const seller = {sellerId}
            assert.equal(binding(listings, 'sellerId', {seller}), productModel ? 'shop' : 'sender')
        }
    }
}
