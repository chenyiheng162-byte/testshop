const assert = require("node:assert/strict")
const vm = require("node:vm")
const store = require("node:fs").readFileSync("qml/pages/subpages/StorePage.qml", "utf8")
const User = { logged: true, getId: () => "seller", getReputation: () => 0 }
const Backend = { getSellerReputation: id => id === "seller" ? 75 : 0 }
const value = new vm.Script(store.match(/property int reputation: (.*)/)?.[1] || "User.getReputation()")
assert.equal(value.runInNewContext({User, Backend}), 75)
assert.equal(store.match(/overviewTab\.reputation/g).length, 2)
User.logged = false
assert.equal(value.runInNewContext({User, Backend}), 0)
