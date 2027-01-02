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

// Even with identical jitter, a gallery should not wake six timers at once.
const interval = qml.match(/interval: (.*)/)[1]
for (const retries of [0, 1, 2]) {
    const delays = Array.from({length: 6}, (_, imageIndex) =>
        vm.runInNewContext(interval, {view: {imageIndex, retries}, Math: {min: Math.min, floor: Math.floor, random: () => 0}}))
    console.log(delays)
    assert.equal(new Set(delays).size, 6)
    assert.ok(delays[0] >= [2000, 4000, 8000][retries] && delays[5] < [4000, 8000, 16000][retries])
}

assert.match(qml, /onClicked: view.reload\(true\)/)
assert.match(qml, /interval: .*Math.random/)
assert.match(product, /parent.reload\(true\)/)
console.log('listing image bindings passed')
