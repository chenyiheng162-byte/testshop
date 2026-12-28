// Run the page's batch and selection handlers with small ListModel stand-ins.
const fs = require("fs")
const vm = require("vm")
const assert = require("assert").strict
const page = fs.readFileSync(__dirname + "/../qml/pages/subpages/MessagesPage.qml", "utf8")
assert.ok(!page.includes("User.getMessages("), "opening the page must not fetch messages synchronously")
assert.ok(!page.includes("getDisplayNameByUserId"))
class Model {
    constructor() { this.rows = [] }
    get count() { return this.rows.length }
    get(i) { return this.rows[i] }
    insert(i, row) { this.rows.splice(i, 0, row) }
    move(i, j, count) { this.rows.splice(j, 0, ...this.rows.splice(i, count)) }
    setProperty(i, key, value) { this.rows[i][key] = value }
    clear() { this.rows = [] }
    destroy() { this.clear() }
}
const ctx = vm.createContext({
    contacts: new Model(), senderList: {}, messageList: {}, messagesPage: {},
    conversation: {createObject: () => new Model()}, threads: {}, selected: "",
    request: 1, failed: false, User: {stopMessages(id) { assert.equal(id, 1) }}
})
for (const name of ["position", "selectSender", "appendBatch", "stopLoading"]) {
    const start = page.indexOf("function " + name + "(")
    assert.ok(start >= 0)
    vm.runInContext(page.slice(start, page.indexOf("\n    }", start) + 6), ctx)
}
const row = (sender_id, stamp, key) => ({sender_id, stamp, key, display_name:"Same", content:"sample"})
ctx.appendBatch([row("a", 1, "old"), row("b", 4, "b")])
assert.equal(ctx.messageList.model.get(0).key, "b")
ctx.selectSender(1, true)
ctx.appendBatch([row("a", 7, "new"), row("a", 3, "mid"), row("c", 9, "c")])
assert.deepEqual(ctx.contacts.rows.map(r => r.sender_id), ["c","a","b"])
assert.equal(ctx.senderList.currentIndex, 1)
assert.deepEqual(ctx.messageList.model.rows.map(r => r.key), ["new","mid","old"])
ctx.appendBatch([row("a", 7, "same-time")])
assert.deepEqual(ctx.messageList.model.rows.map(r => r.key), ["new","same-time","mid","old"])
ctx.stopLoading()
assert.equal(ctx.request, 0)
assert.equal(ctx.contacts.count, 0)
assert.equal(ctx.messageList.model, null)
const all = Array.from({length:1000}, (_,i) => row("s"+i%20, (71*i)%1000, i))
const sorted = all.slice().sort((a,b) => b.stamp-a.stamp)
for (let i=0; i<all.length; i+=32) ctx.appendBatch(all.slice(i,i+32))
assert.deepEqual(ctx.contacts.rows.map(r=>r.sender_id), [...new Set(sorted.map(r=>r.sender_id))])
for (let i=0; i<ctx.contacts.count; ++i) {
    ctx.selectSender(i,true)
    const id = ctx.contacts.get(i).sender_id
    assert.deepEqual(ctx.messageList.model.rows, sorted.filter(r => r.sender_id===id))
}
console.log("PASS newest first, matching display names, selection, reset and 1000 rows")
