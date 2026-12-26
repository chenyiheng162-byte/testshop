// node tests/market/submit_async.cjs
// Run the real QML click and completion handlers. The fake User marks the
// operation busy on dispatch and lets each test deliver the receipt later.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const qml = path => fs.readFileSync('qml/' + path + '.qml', 'utf8')

function handler(ctx, source, name) {
    const method = new RegExp('^([ \\t]*)function ' + name + '(\\([^)]*\\)\\s*\\{[\\s\\S]*?^\\1\\})', 'm')
    const fn = source.match(method)
    if (fn) return vm.runInContext('(function' + fn[2] + ')', ctx)
    const block = source.match(new RegExp('^([ \\t]*)' + name + ':\\s*\\{([\\s\\S]*?)^\\1\\}', 'm'))
    const line = source.match(new RegExp('\\b' + name + ':\\s*([^\\n]+)'))
    assert.ok(block || line, 'Missing ' + name)
    return vm.runInContext('(function () {\n' + (block || line)[block ? 2 : 1] + '\n})', ctx)
}

function click(ctx, source, marker) {
    const index = source.indexOf(marker)
    assert.notEqual(index, -1, marker)
    const button = source.slice(source.lastIndexOf('Button {', index))
    const enabled = button.split('onClicked:')[0].match(/\benabled:\s*([^;\n]+)/)
    const run = handler(ctx, button, 'onClicked')
    return () => {
        if (!enabled || vm.runInContext(enabled[1], ctx)) run()
    }
}

{
    let orders = 0
    const User = {ordering: false, createOrder() { ++orders; this.ordering = true }}
    const submit = click(vm.createContext({User}), qml('pages/OrderCheckoutPage'), 'Place order')
    submit()
    submit()
    assert.equal(orders, 1, 'A second click while awaiting an order receipt must be ignored')
    User.ordering = false
    submit()
    assert.equal(orders, 2)
}

{
    const source = qml('pages/ProfilePage').split('id: rateDialog')[1]
    const ratings = []
    const User = {rating: false, rateSeller(...args) { ratings.push(args); this.rating = true }}
    const ctx = vm.createContext({
        User, userModel: {monero_address: 'seller'}, rateDialog: {},
        rateButtonGroup: {checkedButton: {buttonValue: 1}}, commentTextArea: {text: 'Good'}
    })
    ctx.rateDialog.accept = handler(ctx, source, 'onAccepted')
    const rate = click(ctx, source, 'text: "Rate"')
    rate()
    ctx.commentTextArea.text = 'Edited'
    ctx.rateButtonGroup.checkedButton = {buttonValue: 0}
    rate()
    assert.deepEqual(ratings, [['seller', 1, 'Good']])
    assert.equal(ctx.commentTextArea.text, 'Edited')
}

{
    const table = qml('components/InventoryTable')
    const rows = [null, {checked: false}, {checked: true, listingKey: 'shirt',
        children: [null, {children: [null, null, {text: 'Shirt'}]}]}]
    const User = {editingInventory: true}
    const ctx = vm.createContext({User, listView: {count: rows.length, itemAtIndex: index => rows[index]}})
    const selection = handler(ctx, table, 'getSelectedItemsListingKeys')
    assert.deepEqual(Array.from(selection()), ['shirt'], 'Skip missing or unselected delegates')
    const enabled = table.match(/id:\s*delegateRow[^}]*?enabled:\s*([^;\n]+)/)
    assert.ok(enabled, 'Disable stock edits while waiting')
    assert.equal(vm.runInContext(enabled[1], ctx), false)
    User.editingInventory = false
    assert.equal(vm.runInContext(enabled[1], ctx), true)
}

function productForm() {
    const images = [{status: 1, source: 'photo'}, {status: 0, source: ''}, {status: 1, source: 'back'}]
    const field = {text: '', currentText: 'New', find: () => 0, reset() {}}
    const form = {
        productNameField: {text: 'Blue shirt'}, productPriceField: {text: '12.50'},
        productDescriptionEdit: {text: 'Cotton'}, productQuantityField: {text: '5'},
        currencyBox: {currentText: 'USD'}, productConditionBox: field, productWeightField: field,
        productCodeField: field, productCategoryBox: field, quantityPerOrderField: field,
        productTagsField: {tags: () => [], clearTags() {}}, subCategoryRepeater: {count: 0},
        productLocationBox: {currentText: 'Paris', contentItem: {text: 'Paris'}, model: ['Paris'], find: () => 0},
        variationsPopup: {buildVariantsForCpp: () => []},
        deliveryOptionsRepeater: {itemAt: () => ({checked: false})},
        shippingCostsItem: {getShippingCosts: () => []}, customRatesItem: {getCustomRates: () => []},
        Image: {Null: 0, Ready: 1, Loading: 2, Error: 3},
        productImageRepeater: {count: images.length, itemAt: i => ({children: [{children: [images[i]]}]})},
        Backend: {urlToLocalFile: path => path, getCategoryIdByName: () => 1, getCurrencyDecimals: () => 2},
        mainScrollView: {ScrollBar: {vertical: {}}}
    }
    for (const type of ['PaymentOption', 'PaymentCoin', 'DeliveryOption', 'ShippingOption']) {
        form[type[0].toLowerCase() + type.slice(1) + 'sItem'] = {
            visible: true, ['is' + type + 'Selected']: () => true,
            ['getSelected' + type + 's']: () => [], ['getSelected' + type + 'sValue']: () => [0],
            ['uncheckAll' + type + 's']() {}
        }
    }
    return form
}

for (const product of [false, true]) {
    const source = product ? qml('components/ProductDialog') : qml('pages/ProfilePage').split('id: messageDialog')[1]
    const busy = product ? 'publishing' : 'sendingMessage'
    const method = product ? 'listProduct' : 'sendMessage'
    const submissions = [], notices = []
    let closed = 0
    const User = {[busy]: false, [method](...args) { submissions.push(args); this[busy] = true; return true }}
    const dialog = {pending: false, accept() { ++closed }, close() { ++closed }}
    const ctx = vm.createContext({
        User, qsTr: value => value, messageBox: {open() { notices.push(this.text) }},
        productDialog: dialog, messageDialog: dialog, userModel: {monero_address: 'seller', public_key: 'test'},
        messageTextArea: {text: 'Question', byteCount: 8, maximumBytes: 470},
        ...productForm()
    })
    Object.defineProperty(ctx, 'pending', {get: () => dialog.pending, set: value => { dialog.pending = value }})
    const draft = product ? ctx.productNameField : ctx.messageTextArea
    const original = draft.text
    const send = click(ctx, source, product ? 'id: listProductButton' : 'text: "Send"')
    if (product) ctx.listProductButton = {clearDraft: handler(ctx, source, 'clearDraft')}
    const finish = handler(ctx, source, product ? 'onListingSubmitted' : 'onMessageSubmitted')
    const reply = (ok, imageError = 0) => { finish(ok, imageError); User[busy] = false }
    if (product) {
        const selected = ctx.productImageRepeater.itemAt(2).children[0].children[0]
        for (const status of [ctx.Image.Loading, ctx.Image.Error]) {
            selected.status = status
            send()
            assert.equal(submissions.length, 0, 'Wait for every selected image')
            assert.equal(dialog.pending, false)
        }
        selected.status = ctx.Image.Ready
    }
    send()
    send()
    assert.equal(submissions.length, 1, method)
    if (product) assert.deepEqual(Array.from(submissions[0][8]), ['photo', '', 'back'])
    else assert.deepEqual(submissions[0], ['seller', original, 'test'])
    assert.equal(dialog.pending, true)
    assert.equal(draft.text, original)
    assert.equal(closed, 0)
    reply(false)
    assert.equal(dialog.pending, false)
    assert.equal(draft.text, original, 'Keep the draft after failure')
    assert.equal(closed, 0)
    send()
    assert.equal(submissions.length, 2)
    handler(ctx, source, 'onClosed')()
    draft.text = 'Changed while closed'
    reply(true)
    assert.equal(draft.text, 'Changed while closed', 'Ignore a receipt for a closed dialog')
    assert.equal(closed, 0)
    send()
    assert.equal(submissions.length, 3)
    if (product) {
        for (const [code, message] of [
            [1, 'Image dimensions must not exceed 1920x1280, 1280x1920, or 1600x1600'],
            [2, 'Image size must not exceed 2 MB']
        ]) {
            reply(false, code)
            assert.equal(notices.pop(), message)
            assert.equal(dialog.pending, false)
            assert.equal(draft.text, 'Changed while closed')
            assert.equal(closed, 0)
            send()
        }
    }
    reply(true)
    assert.equal(closed, 1)
    assert.equal(draft.text, '')
}
