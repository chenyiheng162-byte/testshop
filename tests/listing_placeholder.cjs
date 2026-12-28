// Exercise the delegate's actual handlers, including a refresh at the same URL.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const read = path => fs.readFileSync(path, 'utf8')
const ListingImage = vm.createContext({})
vm.runInContext(read('qml/components/ListingImage.js'), ListingImage)
const resource = 'qml/components/ListingPhoto.qml'
const grid = read('qml/components/CatalogGrid.qml')
const component = grid.includes('NeroshopComponents.ListingPhoto {') ? read(resource) : grid
const Image = {Error: 3, Ready: 1, Loading: 2, Null: 0}
const ctx = vm.createContext({ListingImage, Image})
vm.runInContext('String.prototype.arg = function(v) { return this.replace(/%[12]/, v) }', ctx)
ctx.productImage = ctx
const handler = name => component.match(new RegExp('^( *)' + name + ': (\\{[\\s\\S]*?\\n\\1\\})', 'm'))?.[2]
function refresh(images, key = 'key') {
    ctx.listing = ctx.modelData = {key, product_images: images}
    ctx.status = Image.Loading
    ctx.photo = ListingImage.source(ctx.listing)
    ctx.failedPhoto = ''
    vm.runInContext(handler('onListingChanged') || 'source = photo', ctx)
}
function fail() {
    ctx.status = Image.Error
    vm.runInContext(handler('onStatusChanged'), ctx)
}
const visible = () => vm.runInContext(component.match(/visible: (.*Image\.Error.*)/)?.[1] || 'false', ctx)
const thumbnail = 'image://listing?id=key&image_id=thumbnail.jpg'
refresh([])
assert.equal(ctx.source, thumbnail)
fail()
assert.ok(visible(), 'a missing thumbnail must show the bundled icon')
const photos = [{name: 'missing.png'}]
refresh(photos)
assert.ok(!visible())
fail()
assert.equal(ctx.source, thumbnail)
ctx.status = Image.Ready
assert.ok(!visible())
fail()
assert.ok(visible())
refresh(photos)
assert.equal(ctx.source, 'image://listing?id=key&image_id=missing.png')
ctx.status = Image.Ready
assert.ok(!visible())
refresh([{name: 'new.png'}], 'other')
assert.equal(ctx.source, 'image://listing?id=other&image_id=new.png')
for (const path of ['components/CatalogGrid', 'components/CatalogList', 'components/InventoryTable',
                    'pages/HomePage', 'pages/ProfilePage']) {
    assert.match(read('qml/' + path + '.qml'), /NeroshopComponents\.ListingPhoto \{[^}]*listing: .*modelData/)
}
for (const file of [resource, 'assets/images/image_gallery.png']) {
    assert.ok(fs.existsSync(file) && read('qml.qrc').includes('<file>' + file + '</file>'))
}
assert.match(component, /source: "qrc:\/assets\/images\/image_gallery\.png"/)
assert.match(component, /color: .*Style\.moneroGrayColor/)
if (fs.existsSync('qml/components/ProductGallery.qml'))
    assert.match(read('qml/components/ProductGallery.qml'), /This photo could not be loaded/)
console.log('PASS missing photo, thumbnail fallback, local icon and refresh')
