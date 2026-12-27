const assert = require('node:assert/strict')
const fs = require('node:fs')
const source = fs.readFileSync('qml/pages/ProductPage.qml', 'utf8')
const body = source.match(/id: cartButton[\s\S]+?onClicked: \{([\s\S]+?)\n                                \}/)[1]
const click = new Function('User', 'messageBox', 'qsTr', 'quantityBox', 'productPage', 'Enum', 'stockStatusText', 'productNameText', body)
String.prototype.arg = function(value) { return this.replace(/%\d/, value) }
const errors = {Missing: 1, Full: 2, ItemOutOfStock: 3, ItemQuantitySurpassed: 4}
for (const [logged, added, error, expected] of [
    [true, 1, 0, /1 of 2/],
    [true, 2, 0, undefined],
    [true, 0, errors.ItemQuantitySurpassed, /maximum/],
    [false, 0, 0, /Sign in/]
]) {
    let calls = 0
    const user = {logged, cartQuantity: 1, addToCart(key, n) {
        ++calls
        assert.deepEqual([key, n], ['one', 2])
        this.cartQuantity += added
        return error
    }}
    const message = {open() { this.opened = true }}
    const quantity = {value: 2}
    click(user, message, text => text, quantity, {model: {key: 'one'}}, {CartError: errors},
          {stockAvailable: 20}, {text: 'Tea'})
    assert.equal(calls, logged ? 1 : 0)
    assert.equal(quantity.value, added ? 1 : 2)
    assert.equal(!!message.opened, !!expected)
    if (expected) assert.match(message.text, expected)
}
