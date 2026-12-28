// Run each primary photo binding with old and current listing data.
const fs = require('node:fs')
const assert = require('node:assert/strict')
const vm = require('node:vm')
const helper = 'qml/components/ListingImage.js'
const ListingImage = vm.createContext({})
if (fs.existsSync(helper)) {
    assert.ok(fs.readFileSync('qml.qrc', 'utf8').includes('<file>' + helper + '</file>'))
    vm.runInContext(fs.readFileSync(helper, 'utf8'), ListingImage)
}
for (const file of ['pages/HomePage', 'components/CatalogGrid', 'pages/ProductPage', 'components/InventoryTable',
                    'components/CatalogList', 'pages/ProfilePage']) {
    const qml = fs.readFileSync('qml/' + file + '.qml', 'utf8')
    const gallery = qml.includes('NeroshopComponents.ProductGallery {')
    if (!gallery) assert.match(qml, /NeroshopComponents\.ListingPhoto \{/)
    const source = gallery ? null : fs.readFileSync('qml/components/ListingPhoto.qml', 'utf8')
        .match(/source = (ListingImage\.source\(listing\))/)[1]
    for (const product_images of [undefined, null, [], [null], [{}], [{name: ''}], [{name: 'old.jpg'}], [{name: 'hash.png'}, {name: 'b.jpg'}]]) {
        const modelData = {key: 'key', product_images}
        const context = vm.createContext({ListingImage, modelData, listing: modelData, productPage: {model: modelData}})
        vm.runInContext('String.prototype.arg = function (v) { return this.replace(/%[12]/, v) }', context)
        const expected = product_images?.[0]?.name || 'thumbnail.jpg'
        if (gallery) {
            const component = fs.readFileSync('qml/components/ProductGallery.qml', 'utf8')
            const thumbnail = fs.readFileSync('qml/components/ListingThumbnail.qml', 'utf8')
            const evaluate = (text, name) => vm.runInContext(text.match(new RegExp(name + ': (.+(?:\\n +[?:].+)*)'))[1], context)
            Object.assign(context, {listingKey: modelData.key, productImages: product_images || [], currentImageIndex: 0,
                primaryFailed: false, fallbackFailed: false})
            context.productPage.listing = modelData
            context.root = context
            context.fallbackThumbnail = evaluate(qml, 'fallbackThumbnail')
            context.imageName = evaluate(component, 'activeImageName')
            context.fallbackToThumbnail = evaluate(component, 'fallbackToThumbnail')
            context.primarySource = evaluate(thumbnail, 'primarySource')
            assert.equal(evaluate(thumbnail, 'resolvedSource'), 'image://listing?id=key&image_id=' + expected)
            continue
        }
        assert.equal(vm.runInContext(source, context), 'image://listing?id=key&image_id=' + expected)
    }
    console.log('PASS', file)
}
