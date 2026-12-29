// Run the real QML source function without Qt. Run from the repository root.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')

const path = 'qml/components/ListingImage.qml'
assert.ok(fs.readFileSync('qml.qrc', 'utf8').includes('<file>' + path + '</file>'),
          'listing image component must be bundled')
const product = fs.readFileSync('qml/pages/ProductPage.qml', 'utf8')
assert.equal((product.match(/listing: productPage\.model/g) || []).length, 2)
assert.match(product, /productImage\.imageIndex = index/)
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
console.log('listing image bindings passed')
