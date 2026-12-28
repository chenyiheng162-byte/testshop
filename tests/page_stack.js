// Run with node tests/page_stack.js. Exercise the functions in main.qml with
// a synchronous StackView double. Only items made by the stack die on removal.
const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const { test } = require("node:test")
const qml = fs.readFileSync(__dirname + "/../qml/main.qml", "utf8")
const stack = qml.split("    StackView {")[1].split("\n    }")[0]
const url = name => "qrc:/qml/pages/" + name + "Page.qml"

function app() {
    const live = new Set()
    const items = [{}] // MainPage
    const types = {HomePage: class {}, CatalogPage: class {}, MessagesPage: class {}}
    const env = {
        ...types, live, Component: {Ready: 1}, StackView: {Immediate: 0, PushTransition: 1},
        navBar: {checkButtonByIndex(i) { env.checked = i }, uncheckAllButtons() { env.checked = -1 }},
        searchBar: {children: [{text: "hat"}], searchTerm: "hat"},
        Qt: {createComponent(source) {
            return {status: 1, createObject(parent, props) {
                const Type = types[source.split("/").pop().split(".")[0]] || class {}
                const item = Object.assign(new Type(), props, {
                    source, destroy() { assert(live.delete(item)) }
                })
                live.add(item)
                return item
            }}
        }},
        get depth() { return items.length },
        get currentItem() { return items[items.length - 1] },
        get canGoBack() { return vm.runInContext(back, env) },
        get(i) { return items[i] },
        push(page, props) {
            const item = page.createObject ? page.createObject(null, props) : page
            item.owned = !!page.createObject
            items.push(item)
            return item
        },
        pop(target) {
            const until = target === null ? 1 : items.length - 1
            while (items.length > until) {
                const item = items.pop()
                if (item.owned) item.destroy()
            }
        },
        replace(target, page, props) {
            const i = items.indexOf(target)
            assert(i > 0)
            while (items.length > i) env.pop()
            return env.push(page, props)
        }
    }
    const back = stack.match(/property bool canGoBack: (.*)/)[1]
    env.pageStack = env
    const props = Array.from(stack.matchAll(/property (?:var|string) (\w+): (.*)/g),
        m => "var " + m[1] + " = " + m[2])
    vm.runInNewContext(props.join("\n") + "\n" + stack.slice(stack.indexOf("function ")), env)
    env.open = (name, props) => props ? env.pushPageWithProperties(url(name), props) : env.pushPage(url(name), 0)
    return env
}

test("top-level navigation discards the previous branch", () => {
    const s = app()
    for (let i = 0; i < 50; ++i) {
        s.open("Home")
        s.open("Catalog", {categoryId: i})
        s.open("Product", {model: {key: i}})
        s.open("subpages/Orders")
        s.open("Cart")
        s.open("OrderCheckout")
        s.open("Catalog", {searchTerm: String(i)})
        s.open("Home")
        assert.deepEqual([s.depth, s.live.size], [2, 1])
        assert.equal(s.currentItem.source, url("Home"))
    }
})

test("Back keeps the catalog, seller, and message list instances", () => {
    const s = app()
    s.open("Home")
    s.open("Catalog", {searchTerm: "hat"})
    const catalog = s.currentItem
    Object.assign(catalog, {page: 4, scroll: 324, filter: "blue", sort: "price"})
    s.open("Product", {model: {key: "a"}})
    const product = s.currentItem
    s.open("Profile", {productModel: product.model})
    const profile = s.currentItem
    profile.draft = "unfinished"
    s.open("Product", {model: {key: "b"}})
    s.goBack()
    assert.equal(s.currentItem, profile)
    assert.equal(profile.draft, "unfinished")
    s.goBack()
    assert.equal(s.currentItem, product)
    s.goBack()
    assert.equal(s.currentItem, catalog)
    assert.deepEqual([catalog.page, catalog.scroll, catalog.filter, catalog.sort, catalog.searchTerm],
                     [4, 324, "blue", "price", "hat"])
    s.open("subpages/Messages")
    const messages = s.currentItem
    s.open("Profile", {messagesModel: {sender_id: "a"}})
    s.goBack()
    assert.equal(s.currentItem, messages)
    assert.equal(s.checked, 2)
})

test("wallet and listing drafts survive tab changes only for this session", () => {
    const s = app()
    for (const tab of ["subpages/Wallet", "subpages/Store"]) {
        s.open(tab)
        s.currentItem.draft = tab
    }
    for (const tab of ["subpages/Wallet", "subpages/Store"]) {
        s.open("subpages/Account")
        s.open(tab)
        assert.equal(s.currentItem.draft, tab)
        assert.equal(s.depth, 2)
        assert.equal(s.live.size, 2)
    }
    s.goToMain()
    assert.equal(s.searchBar.searchTerm, "")
    assert.equal(s.depth, 1)
    assert.equal(s.live.size, 0)
    s.open("subpages/Store")
    assert.equal(s.currentItem.draft, undefined)
})

test("duplicate destinations and returning to login", () => {
    const s = app()
    s.open("Home")
    s.open("Catalog", {searchTerm: "hat"})
    const first = s.currentItem
    s.open("Catalog", {searchTerm: "hat"})
    assert.equal(s.currentItem, first)
    s.open("Catalog", {searchTerm: "coat"})
    assert.equal(s.currentItem.searchTerm, "coat")
    assert(!s.live.has(first))
    s.open("Product", {model: {key: "a"}})
    s.open("Profile", {productModel: {seller_id: "b"}})
    s.goToMain()
    assert.deepEqual([s.depth, s.live.size], [1, 0])
    s.open("Home")
    s.goBack()
    assert.equal(s.currentItem.source, url("Home"))
})
