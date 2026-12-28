// Run the form handlers with inert controls. No photos or listings are saved.
const assert = require('node:assert/strict')
const vm = require('node:vm')
const read = name => require('node:fs').readFileSync('qml/components/' + name + '.qml', 'utf8')
const dialog = read('ProductDialog')
const wizard = read('VariationWizard')
function click(id, context) {
    const body = dialog.split('id: ' + id)[1].match(/^( *)onClicked: \{([\s\S]*?)^\1\}/m)[2]
    vm.runInNewContext('(function () {' + body + '})()', context)
}
const Image = {Null: 0, Ready: 1, Loading: 2, Error: 3}
const messageBox = {open() { this.shown = true }}
const qsTr = text => text
const form = {
    Image, messageBox, qsTr, productNameField: {text: 'Shirt'}, productPriceField: {text: '3'},
    productDescriptionEdit: {}, productQuantityField: {}, productCodeField: {text: ''},
    productConditionBox: {find() {}}, productWeightField: {text: ''}, quantityPerOrderField: {text: ''},
    productCategoryBox: {find() {}, reset() {}}, productTagsField: {tags() {}, clearTags() {}},
    currencyBox: {currentText: 'USD'}, subCategoryRepeater: {count: 0},
    productLocationBox: {currentText: 'Unspecified', contentItem: {text: 'Online'},
        model: ['Unspecified', 'Online'], find(text) { return this.model.indexOf(text) }},
    deliveryOptionsRepeater: {itemAt: () => ({checked: false})},
    shippingCostsItem: {getShippingCosts() {}}, customRatesItem: {getCustomRates() {}},
    productImageRepeater: {count: 1, itemAt: () => ({children: [{children: [
        {status: Image.Ready, source: 'a.jpg', prepared: {id: 0}}
    ]}]})},
    User: {listProduct(...args) { this.args = args; return 'key' }},
    Backend: {uploadImageToObject: source => ({source, name: 'a.jpg'}), urlToLocalFile: path => path,
        isSupportedImageDimension: () => true, isSupportedImageSizeBytes: () => true,
        getCategoryIdByName: () => 0, getCurrencyDecimals: () => 2,
        saveProductThumbnail() {}, saveProductImage() {}, saveProductImages() {}},
    productDialog: {close() {}}, mainScrollView: {ScrollBar: {vertical: {}}}
}
for (const type of ['PaymentOption', 'PaymentCoin', 'DeliveryOption', 'ShippingOption']) {
    form[type[0].toLowerCase() + type.slice(1) + 'sItem'] = {
        ['is' + type + 'Selected']: () => true, ['getSelected' + type + 's']() {},
        ['getSelected' + type + 'sValue']() {}, ['uncheckAll' + type + 's']() {}
    }
}
const variants = vm.createContext({
    variantModel: [{option: 'Color', value: 'Blue'}], variantListView: {model: ['Blue']},
    optionCombo: {fixedOption: 'Color', currentIndex: 1}, optionCombo2: {currentIndex: 1},
    valuesField: {text: 'Red'}, valuesField2: {text: 'L'}, weightUnit: 'kg',
    baseProductWeight: 1, baseProductCondition: 'New', baseProductPrice: 3, baseProductQuantity: 1
})
vm.runInContext(wizard.split('property var variantModel: []')[1].split('ColumnLayout {')[0], variants)
form.variationsPopup = variants
const location = form.productLocationBox
const checks = {
    enter() {
        const handler = dialog.split('id: productLocationBox')[1].split('radius:')[0].match(/onAccepted: \{([\s\S]*?)\n +\}/)
        if (handler) vm.runInNewContext(handler[1], {editText: 'Unknown', model: location.model, find: () => -1})
        assert.equal(location.model.length, 2)
    },
    invalid() {
        location.contentItem.text = 'Unknown'
        click('listProductButton', form)
        assert.equal(form.User.args, undefined)
        assert.equal(variants.variantModel.length, 1)
        location.contentItem.text = 'Online'
    },
    precision() {
        const value = dialog.match(/readonly property bool excessDecimals: \{([^}]*)\}/)
        assert.ok(value)
        const check = text => vm.runInNewContext('(function(){' + value[1] + '})()', {...form, text})
        assert.equal(check("1.230"), false)
        assert.equal(check("0.001"), true)
        form.productPriceField.excessDecimals = true
        click('listProductButton', form)
        assert.equal(form.User.args, undefined)
        form.productPriceField.excessDecimals = false
    },
    failed() {
        const submit = form.User.listProduct
        form.User.listProduct = () => ""
        click('listProductButton', form)
        form.User.listProduct = submit
        assert.equal(form.productNameField.text, 'Shirt')
        assert.equal(variants.variantModel.length, 1)
    },
    submit() {
        click('listProductButton', form)
        assert.equal(form.User.args[13], 'Online')
    },
    variations() {
        assert.equal(form.User.args[3][0].options.color, 'Blue')
        assert.equal(variants.buildVariantsForCpp().length, 0)
        assert.equal(variants.variantListView.model.length, 0)
        assert.equal(variants.optionCombo.fixedOption + variants.valuesField.text + variants.valuesField2.text, '')
        assert.ok(!dialog.includes('text: "Debug"'))
    },
    photos() {
        for (const status of [Image.Null, Image.Ready]) {
            let opened = false
            messageBox.shown = false
            click('chooseFileButton', {Image, qsTr, index: 1, messageBox,
                productImageRepeater: {itemAt: () => ({children: [{children: [{status}]}]})},
                productImageFileDialog: {open() { opened = true }}})
            assert.equal(opened, status === Image.Ready)
            assert.equal(messageBox.shown, !opened)
        }
    }
}
for (const [name, check] of Object.entries(checks)) {
    try { check(); console.log('PASS', name) }
    catch (error) { console.error('FAIL', name, error.message); process.exitCode = 1 }
}
