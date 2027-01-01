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

const reload = qml.match(/function reload\(manual\) \{[\s\S]*?\n    }/)[0]
const state = {status: 3, retryLimit: 3, Image: {Error: 3}, retries: 3, retry: {stop() {}}, Qt: {binding: f => f()}}
state.view = {imageSource: () => url}
vm.runInNewContext(reload + '; reload(true)', state)
assert.equal(state.retries, 0)
assert.equal(state.source, url)
state.retryLimit = 0
state.source = 'preview'
vm.runInNewContext(reload + '; reload(true)', state)
assert.equal(state.source, 'preview', 'a card retry must never bind the gallery source')
assert.match(qml, /onClicked: view.reload\(true\)/)
assert.match(qml, /interval: .*Math.random/)
assert.match(product, /parent.reload\(true\)/)
console.log('listing image bindings passed')

const card = fs.readFileSync('qml/components/CardImage.qml', 'utf8')
assert.ok(fs.readFileSync('qml.qrc', 'utf8').includes('<file>qml/components/CardImage.qml</file>'))
for (const page of ['pages/HomePage', 'pages/ProfilePage', 'components/CatalogGrid', 'components/CatalogList']) {
    const delegate = fs.readFileSync('qml/' + page + '.qml', 'utf8')
    assert.match(delegate, /CardImage \{[^}]*listing: modelData[^}]*automatic: settingsDialog.loadThumbnails/)
}
const home = fs.readFileSync('qml/pages/HomePage.qml', 'utf8')
assert.match(home, /Flickable\s*\{\s*id: scrollView\b[^}]*contentHeight: homeGrid\.implicitHeight/)
assert.match(home, /CardImage \{[^}]*viewport: scrollView\s+automatic:/)
const settings = fs.readFileSync('qml/components/SettingsDialog.qml', 'utf8')
assert.match(settings, /Settings.getBool\("catalog\/load_thumbnails", true\)/)
assert.match(settings, /Settings.setBool\("catalog\/load_thumbnails", checked\)/)

// Reconnect re-arms the normal card binding. ListingImage.reload would fetch the original.
assert.match(card, /property bool daemonReady: .*Backend\.imageNetworkReady/)
const reconnect = card.match(/onDaemonReadyChanged: (\{[\s\S]*?\n    })/)[1]
for (const [daemonReady, automatic, inRange, status, expected] of [
    [true,true,true,3,true], [false,true,true,3,false], [true,false,true,3,false],
    [true,true,false,3,false], [true,true,true,1,false]
]) {
    let starts = 0
    const state = {daemonReady, automatic, inRange, status, retriedOnConnect: false, settled: true, Image: {Error: 3},
                   settle: {restart() { ++starts }}}
    vm.runInNewContext(reconnect, state)
    vm.runInNewContext(reconnect, state) // A second readiness notification cannot loop.
    assert.equal(starts, Number(expected))
    assert.equal(state.settled, !expected)
}

function checkCard(text, base) {
    const near = vm.runInNewContext('(' + text.match(/function nearViewport\([\s\S]*?\n    }/)[0] + ')')
    const viewport = {width: 600, height: 400, contentX: 0, contentY: 0, contentItem: {}}
    const tile = {x: 0, y: 200, width: 192, height: 192,
                  parent: {x: 0, y: 500, parent: viewport.contentItem}}
    const state = {tile, viewport, nearViewport: near, visible: true, imageSource: source,
                   listing, automatic: true, settled: true}
    vm.runInNewContext(text.match(/function cardSource\([\s\S]*?\n    }/)[0], state)
    function urlAt(top) {
        viewport.contentY = top
        state.inRange = vm.runInNewContext(text.match(/bool inRange: (.*)/)[1], state)
        return vm.runInNewContext(text.match(/source: (.*)/)[1], state)
    }
    const expected = url + '/' + manifest
    assert.equal(urlAt(0), '')
    assert.equal(urlAt(280), expected + '/card')
    assert.equal(urlAt(700), expected + '/card')
    tile.parent.y += 500
    assert.equal(urlAt(700), '', 'a layout change can move the card off screen')
    tile.parent.y -= 500
    assert.equal(urlAt(925), '', 'scrolling away releases the source')
    state.visible = false
    assert.equal(urlAt(700), '')
    state.visible = true
    state.automatic = false
    assert.equal(urlAt(700), expected + '/local')
    const thumb = {name: 'd'.repeat(64) + '.jpg', manifest: 'thumb:512:32768:' + 'd'.repeat(64)}
    const preview = 'image://listing/' + key + '/' + thumb.name + '/' + thumb.manifest
    state.listing = {...listing, thumbnail_image: thumb}
    assert.equal(urlAt(700), preview + '/local')
    state.automatic = true
    assert.equal(urlAt(700), preview + '/card')
    assert.equal(source(state.listing, 0), expected + '/cover', 'gallery still uses originals')
    assert.equal(urlAt(925), '')
    for (const invalid of [null, {}, {name}, {manifest}, {name, manifest}, {...thumb, manifest: 1}]) {
        state.listing = {...listing, thumbnail_image: invalid}
        assert.equal(urlAt(700), '', 'bad preview never starts a full download')
    }
    for (const product_images of [undefined, []]) {
        state.listing = {key, product_images}
        for (const automatic of [false, true]) {
            state.automatic = automatic
            assert.equal(urlAt(700), 'image://listing?id=' + key + '&image_id=thumbnail.jpg')
        }
    }
    state.settled = false
    assert.equal(urlAt(700), '')

    const view = {status: 3, showPlaceholder: true}
    const ctx = {view, Image: {Ready: 1, Error: 3}, status: view.status,
                 retries: 0, retryLimit: Number(text.match(/retryLimit: (\d+)/)[1]),
                 retry: {restart() { assert.fail('card retried') }}}
    vm.runInNewContext(base.match(/onStatusChanged: (.*)/)[1], ctx)
    const click = base.match(/enabled: (.*)/)[1]
    view.retryLimit = ctx.retryLimit
    assert.equal(vm.runInNewContext(click, ctx), false, 'cards must let product clicks through')
    view.retryLimit = Number(base.match(/retryLimit: (\d+)/)[1])
    assert.equal(vm.runInNewContext(click, ctx), true, 'failed gallery images allow manual retry')
    const placeholder = base.match(/visible: (.*)/)[1]
    assert.ok(vm.runInNewContext(placeholder, ctx), 'show the placeholder on failure')
    assert.match(base, /source: "qrc:\/assets\/images\/image_gallery.png"/)
    if (base.includes('property bool showPlaceholder:')) {
        view.showPlaceholder = false
        assert.ok(!vm.runInNewContext(placeholder, ctx), 'respect a custom placeholder')
        view.showPlaceholder = true
    }
    view.status = 1
    assert.ok(!vm.runInNewContext(placeholder, ctx))
}
checkCard(card, qml)
if (process.argv.includes('--negative')) {
    assert.throws(() => checkCard(card.replace('y + item.height > -32', 'true'), qml),
                  /scrolling away releases the source/)
    assert.throws(() => checkCard(card, qml.replace('view.status !== Image.Ready', 'false')),
                  /show the placeholder on failure/)
    console.log('Offscreen and missing placeholder mutations rejected')
}
console.log('Card viewport, first photo, local mode and placeholder passed')
