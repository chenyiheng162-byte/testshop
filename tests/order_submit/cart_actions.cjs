// The cart can stay on the page stack while a checkout request is pending.
const assert = require('node:assert/strict')
const read = f => require('node:fs').readFileSync(f, 'utf8')
const qml = read('qml/pages/CartPage.qml')
for (const label of ['−1', 'Remove', 'Checkout']) {
    const control = qml.split('text: qsTr("' + label + '")')[1].split('onClicked:')[0]
    assert.match(control, /enabled: .*?!User\.ordering/, label)
}
const guard = read('src/gui/user_manager.cpp').split('UserManager::removeFromCart(')[1].split('_user->remove_from_cart')[0]
assert.match(guard, /if \(isOrdering\(\)\) return false/)
const remove = read('src/core/market/cart.cpp').split('bool Cart::remove(')[1].split('return true;')[0]
assert.ok(remove.indexOf('pending_removals.erase(listing_key)') > remove.indexOf('sqlite3_changes'))
assert.match(read('src/core/market/order.cpp'), /cart\.listing_names\.erase\(item.key\)/)
