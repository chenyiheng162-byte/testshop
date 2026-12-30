// Run the real QML source function without Qt. Run from the repository root.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')

const path = 'qml/components/ListingImage.qml'
assert.ok(fs.readFileSync('qml.qrc', 'utf8').includes('<file>' + path + '</file>'),
          'listing image component must be bundled')
const qml = fs.readFileSync(path, 'utf8')
const fn = qml.match(/function imageSource\([\s\S]*?\n    }/)[0]
const source = vm.runInNewContext('(' + fn + ')')
const key = 'a'.repeat(64)
const name = 'b'.repeat(64) + '.png'
const manifest = '123:16384:' + 'c'.repeat(64)
const url = 'image://listing/' + key + '/' + name

for (const item of [null, {}, {key}, {key, product_images: []}, {key, product_images:[null]}])
    assert.equal(source(item, 0), '')
const listing = {key, product_images: [{name, id: 3, manifest}, {name, id: 5}]}
assert.equal(source(listing, 0), url + '/' + manifest + '/cover')
assert.equal(source(listing, 1), url)
assert.equal(source(listing, 2), '')
assert.equal(source(listing, -1), '')
listing.product_images[1].name = '../file?x#y'
assert.ok(!source(listing, 1).includes('../'))
for (const change of ['ImageIndex', 'Listing']) {
    const handler = qml.match(new RegExp('on' + change + 'Changed: (.*)'))
    assert.ok(handler, change + ' must reset retries')
    const state = {retries: 3, retry: {running: true, stop() { this.running = false }}}
    vm.runInNewContext(handler[1], state)
    assert.equal(state.retries, 0)
    assert.equal(state.retry.running, false)
}

for (const page of ['pages/HomePage', 'components/CatalogGrid', 'components/CatalogList', 'pages/ProfilePage']) {
    const text = fs.readFileSync('qml/' + page + '.qml', 'utf8')
    const expression = text.match(/\.arg\((modelData\.product_images.*)\)/)[1]
    for (const product_images of [undefined, [], [{name}]]) {
        assert.equal(vm.runInNewContext(expression, {modelData: {product_images}}),
                     product_images && product_images.length ? name : 'thumbnail.jpg')
    }
}

const reload = qml.match(/function reload\(manual\) \{[\s\S]*?\n    }/)[0]
const state = {status: 3, Image: {Error: 3}, retries: 3, retry: {stop() {}}, Qt: {binding: f => f()}}
state.view = {imageSource: () => url}
vm.runInNewContext(reload + '; reload(true)', state)
assert.equal(state.retries, 0)
assert.equal(state.source, url)
assert.match(qml, /onClicked: view.reload\(true\)/)
assert.match(qml, /interval: .*Math.random/)

// The product page and cart draw photos with ListingThumbnail, which must build the same URL
const thumb = fs.readFileSync('qml/components/ListingThumbnail.qml', 'utf8')
const binding = thumb.match(/readonly property string primarySource: ([\s\S]*?)\n    property int retries/)[1]
const context = vm.createContext({encodeURIComponent})
vm.runInContext(`String.prototype.arg = function (v) {
    const n = Math.min(...this.match(/%\\d/g).map(m => +m[1]))
    return this.split('%' + n).join(v) }`, context)
const thumbSource = (listingKey, photoName, manifest) =>
    vm.runInContext('(' + binding + ')', Object.assign(context, {listingKey, photoName, manifest}))
assert.equal(thumbSource(key, name, manifest), url + '/' + manifest)
assert.equal(thumbSource(key, name, ''), 'image://listing?id=' + key + '&image_id=' + name)
assert.equal(thumbSource('', name, manifest), '')
assert.equal(thumbSource(key, '', manifest), '')
const again = thumb.match(/function reload\(manual\) \{[\s\S]*?\n    }/)[0]
const failed = {primaryFailed: true, fallbackFailed: true, retries: 2, retry: {stop() {}}}
vm.runInNewContext(again + '; reload(false)', failed)
assert.deepEqual([failed.primaryFailed, failed.fallbackFailed, failed.retries], [false, false, 3])
assert.match(thumb, /root\.manifest && root\.retries < 3\) retry\.restart\(\)/)
assert.match(thumb, /onPrimarySourceChanged: \{\s*retry\.stop\(\)\s*retries = 0/)
const gallery = fs.readFileSync('qml/components/ProductGallery.qml', 'utf8')
assert.match(gallery, /onSelectImage: mainImage\.reload\(true\)/)
assert.match(gallery, /parent\.reload\(true\)/)
assert.match(fs.readFileSync('qml/components/CartItemRow.qml', 'utf8'), /manifest: root\.r\.imageManifest/)
// The checkout summary must pass the record, or other sellers' photos only load from disk
assert.match(fs.readFileSync('qml/components/CheckoutSummary.qml', 'utf8'), /record: line\.item\.photo\b/)
assert.match(fs.readFileSync('qml/pages/OrderCheckoutPage.qml', 'utf8'), /photo: photos && photos\.length \? photos\[0\] : null/)
console.log('listing image bindings passed')
