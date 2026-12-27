// Run from the repository root with node tests/market/seller_profile.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const page = fs.readFileSync('qml/pages/ProfilePage.qml', 'utf8')

const blockingReads = [...page.matchAll(/Backend\.(getUser|getSellerRatings|getInventory)\(/g)]
assert.deepEqual(blockingReads.map(match => match[1]), [], 'ProfilePage still waits for the daemon')

const profile = page.match(/SellerProfile\s*{([^}]+)}/)[1]
const listings = page.match(/model: ListingsModel\s*{([^}]+)}/)[1]
const read = (name, context, model = profile) => {
    const expression = model.match(new RegExp(name + ': (.+)'))[1]
    return vm.runInNewContext(expression, context)
}
for (const hideNsfwProducts of [false, true]) {
    for (const hideIllicitProducts of [false, true]) {
        const settingsDialog = {hideNsfwProducts, hideIllicitProducts}
        for (const sellerId of ['', 'shop']) {
            const seller = {sellerId}
            assert.equal(read('active', {seller}, listings), !!sellerId)
            assert.equal(read('sellerId', {seller}, listings), sellerId)
            assert.equal(read('hideNsfw', {settingsDialog}, listings), hideNsfwProducts)
            assert.equal(read('hideIllicit', {settingsDialog}, listings), hideIllicitProducts)
        }
    }
}
const messagesModel = {sender_id: 'sender'}
const productModel = {seller_id: 'shop'}
assert.equal(read('sellerId', {productModel: null, messagesModel: null}), '')
assert.equal(read('sellerId', {productModel: null, messagesModel}), 'sender')
assert.equal(read('sellerId', {productModel, messagesModel: null}), 'shop')
assert.equal(read('sellerId', {productModel, messagesModel}), 'shop')

const ready = page.match(/readonly property bool sellerReady: (.+)/)[1]
const mayContact = userModel => vm.runInNewContext(ready, {userModel, seller: {sellerId: 'shop'}})
assert.equal(mayContact({}), false)
assert.equal(mayContact({monero_address: 'previous'}), false)
assert.equal(mayContact({monero_address: 'shop'}), true)
assert.doesNotMatch(page, /onSellerReadyChanged/)
assert.match(page, /onSellerIdChanged: {\s+if \(messageDialog.visible\) messageDialog.reject\(\)/)
assert.equal([...page.matchAll(/visible: profilePage\.sellerReady\s+implicitHeight: 40\s+text: "(?:Rate|Send)"/g)].length, 2)
assert.match(page, /id: buttonsRow\s+enabled: profilePage\.sellerReady/)
const model = fs.readFileSync('src/gui/listings_model.cpp', 'utf8')
assert.match(model, /!sellerId\.isEmpty\(\) && row\.listing\["seller_id"\]\.toString\(\) != sellerId/)
assert.match(model, /object\["monero_address"\]\.toString\(\) != sellerId/)
assert.match(model, /object\["seller_id"\]\.toString\(\) != sellerId/)
assert.match(model, /&ListingsLoader::loaded, this, &SellerProfile::onLoaded/)
assert.match(model, /loader->cancel\(accountKey\)/)
assert.match(model, /loader->cancel\(it.key\(\)\)/)
console.log('Seller profile bindings and loader wiring passed')
