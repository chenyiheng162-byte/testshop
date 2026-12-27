// Run from the repository root with node tests/market/cart_feedback.cjs.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const page = fs.readFileSync('qml/pages/ProductPage.qml', 'utf8')
const button = page.slice(page.indexOf('id: cartButton'))
const click = button.match(/onClicked: \{([\s\S]*?)\n\s*\}\s*MouseArea/)[1]
const CartError = {Ok: 0, Missing: 1, Full: 2, ItemOutOfStock: 3, ItemQuantitySurpassed: 4,
    ItemQuantityNotSpecified: 5, SellerAddOwnItem: 6}

function add(result, change) {
    const events = []
    const quantityBox = {value: 3}
    const context = {
        Enum: {CartError}, quantityBox, productPage: {model: {key: 'listing'}},
        productNameText: {text: 'Book'}, stockStatusText: {stockAvailable: 2},
        User: {cartQuantity: 5, addToCart(key, n) {
            events.push([key, n])
            this.cartQuantity += change
            return result
        }},
        messageBox: {open: () => events.push('error')},
        toast: {showNotification: text => events.push(text)}, qsTr: text => text
    }
    vm.runInNewContext('String.prototype.arg = function(x) { return this.replace(/%[12]/, x) };' +
        '(function() {' + click + '})()', context)
    return [events, quantityBox.value]
}
assert.deepEqual(add(CartError.Ok, 3), [[['listing', 3], 'Added to cart: 3'], 1])
assert.deepEqual(add(CartError.Ok, 1), [[['listing', 3], 'Added to cart: 1'], 1])
assert.deepEqual(add(CartError.Ok, -1), [[['listing', 3], 'Cart quantity updated'], 1])
for (const code of Object.values(CartError).filter(code => code !== CartError.Ok))
    assert.deepEqual(add(code, 0), [[['listing', 3], 'error'], 3])
