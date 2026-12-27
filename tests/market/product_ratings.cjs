// Evaluate the actual navigation and property expressions without a Qt runtime.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const read = path => fs.readFileSync('qml/' + path + '.qml', 'utf8')
const page = read('pages/ProductPage')
const binding = page.match(/property var starModel:\s*(.+)/)[1]
const uuid = page.match(/ProductRatings\s*{[^}]*listingUuid:\s*(.+)/)?.[1]
const stale = []
for (const route of ['components/CatalogGrid', 'components/CatalogList', 'pages/HomePage', 'pages/ProfilePage']) {
    const navigate = read(route).match(/pageStack\.pushPageWithProperties\("qrc:\/qml\/pages\/ProductPage.qml".+/)[0]
    const modelData = {key:'storage-key', listing_uuid:'listing-id'}
    let productPage
    vm.runInNewContext(navigate, {
        modelData, starsRect:{product_ratings_model:[]},
        pageStack:{pushPageWithProperties(page, props) {productPage = props}}
    })
    assert.equal(productPage.model, modelData, route)
    const productRatings = {}
    for (const ratings of [[], [{stars:4}], [{stars:4},{stars:5}]]) {
        productRatings.ratings = ratings
        const displayed = 'starModel' in productPage ? productPage.starModel
            : vm.runInNewContext(binding, {productRatings, productPage})
        if (displayed !== ratings && ratings.length) {
            stale.push({route, expected:ratings, displayed})
            break
        }
    }
    if (uuid) assert.equal(vm.runInNewContext(uuid, {productPage}), 'listing-id')
}
assert.deepEqual(stale, [], 'product page did not pick up late reviews')
assert.ok(uuid)
for (const model of [null, {}]) {
    assert.equal(vm.runInNewContext(uuid, {productPage:{model}}), '')
}
