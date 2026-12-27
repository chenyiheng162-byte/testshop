// Run from the repository root with node tests/market/seller_profile.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const page = fs.readFileSync('qml/pages/ProfilePage.qml', 'utf8')

const blockingReads = [...page.matchAll(/Backend\.(getUser|getSellerRatings|getInventory)\(/g)]
assert.deepEqual(blockingReads.map(match => match[1]), [], 'ProfilePage still waits for the daemon')

const profile = page.match(/SellerProfile\s*{([^}]+)}/)[1]
const catalogModels = ['components/SearchBar', 'pages/CatalogPage'].map(file =>
    fs.readFileSync('qml/' + file + '.qml', 'utf8').match(/model: ListingsModel\s*{([^}]+)}/)[1])
const read = (name, context, model = profile) => {
    const expression = model.match(new RegExp(name + ': (.+)'))[1]
    return vm.runInNewContext(expression, {User: {logged: true}, profilePage: {visible: true}, ...context})
}
for (const hideNsfwProducts of [false, true]) {
    for (const hideIllicitProducts of [false, true]) {
        const settingsDialog = {hideNsfwProducts, hideIllicitProducts}
        for (const model of [profile, ...catalogModels]) {
            assert.equal(read('hideNsfw', {settingsDialog}, model), hideNsfwProducts)
            assert.equal(read('hideIllicit', {settingsDialog}, model), hideIllicitProducts)
        }
    }
}
const messagesModel = {sender_id: 'sender'}
const productModel = {seller_id: 'shop'}
assert.equal(read('sellerId', {productModel: null, messagesModel: null}), '')
assert.equal(read('sellerId', {productModel: null, messagesModel}), 'sender')
assert.equal(read('sellerId', {productModel, messagesModel: null}), 'shop')
assert.equal(read('sellerId', {productModel, messagesModel}), 'shop')

assert.equal(read('sellerId', {productModel, profilePage: {visible: false}}), '')
assert.equal(read('sellerId', {productModel, User: {logged: false}}), '')

const ready = page.match(/readonly property bool sellerReady: (.+)/)[1]
const mayContact = userModel => vm.runInNewContext(ready, {userModel, seller: {sellerId: 'shop'}})
assert.equal(mayContact({}), false)
assert.equal(mayContact({monero_address: 'previous'}), false)
assert.equal(mayContact({monero_address: 'shop'}), true)
assert.match(page, /id: buttonsRow\s+enabled: profilePage\.sellerReady/)

const photo = page.match(/id: productImage\s+source: (.+)/)[1]
for (const product_images of [undefined, []]) {
    assert.equal(vm.runInNewContext(photo, {modelData: {product_images}}), '')
}
