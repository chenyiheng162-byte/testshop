const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')

const source = fs.readFileSync('qml/pages/subpages/OrdersPage.qml', 'utf8')
const customers = []
const orders = {
    active: true, reads: 0,
    set customerId(id) { customers.push(id) },
    get customerId() { return customers[customers.length - 1] },
    reload() { ++this.reads }
}
const User = {logged: true, id: 'first', getId() { assert(this.logged); return this.id }}
const ordersPage = {orders}
function handler(name) {
    const match = source.match(new RegExp('function ' + name + '\\(\\)\\s*{[^}]*}'))
    assert(match, 'Missing OrdersPage handler ' + name)
    return vm.runInNewContext('(' + match[0] + ')', {User, orders, ordersPage})
}

ordersPage.syncCustomer = handler('syncCustomer')
const account = handler('onUserChanged')
const session = handler('onUserLogged')
const receipt = handler('onOrdersChanged')
ordersPage.syncCustomer()
assert.equal(orders.customerId, 'first')
User.id = 'second' // The logged property did not change.
account()
assert.equal(orders.customerId, 'second')
account() // The next session can use the same address.
assert.deepEqual(customers.slice(-2), ['', 'second'])
receipt()
assert.equal(orders.reads, 1)
orders.active = false
receipt()
assert.equal(orders.reads, 1)
User.logged = false
session()
assert.equal(orders.customerId, '')
User.logged = true
User.id = 'next'
session()
assert.equal(orders.customerId, 'next')
assert(!source.includes('onCartQuantityChanged'))
