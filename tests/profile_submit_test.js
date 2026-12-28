// Run with node --test tests/profile_submit_test.js. Exercise the JavaScript
// handlers with a stub User. This does not load Qt or render the dialogs.
const assert = require("node:assert/strict")
const { readFileSync } = require("node:fs")
const { test } = require("node:test")
const vm = require("node:vm")
const page = readFileSync(__dirname + "/../qml/pages/ProfilePage.qml", "utf8")

// Extract a block up to its closing brace at the same indentation.
function handler(source, name) {
    const match = source.match(new RegExp("^([ ]+)" + name + ": \\{\\n([\\s\\S]*?)^\\1\\}", "m"))
    assert.ok(match, "Missing " + name)
    return "(function() {\n" + match[2] + "\n})()"
}

for (const [dialog, button, field, method] of [
    ["messageDialog", "Send", "messageTextArea", "sendMessage"],
    ["rateDialog", "Rate", "commentTextArea", "rateSeller"]
]) {
    test(button + " keeps the draft until a successful manual retry", () => {
        const source = page.split("id: " + dialog + "\n")[1].split("// background")[0]
        const click = handler(source.split('text: "' + button + '"')[1], "onClicked")
        const draft = { text: "Keep this text" }
        const rating = { buttonValue: 0 }
        const group = { checkedButton: rating }
        const calls = []
        const context = vm.createContext({
            qsTr: text => text, messageBox: { open() {} },
            seller: { reload() {} },
            Backend: { getSellerRatings() { return [] } },
            userModel: { monero_address: "seller", public_key: "key" },
            [field]: draft, rateButtonGroup: group,
            User: { [method](...args) { calls.push(args); return calls.length === 2 } },
            [dialog]: {
                visible: true,
                accept() {
                    this.visible = false
                    if (source.includes("onAccepted:")) vm.runInContext(handler(source, "onAccepted"), context)
                }
            }
        })
        vm.runInContext(click, context)
        assert.equal(calls.length, 1)
        assert.equal(draft.text, "Keep this text")
        assert.equal(group.checkedButton, rating)
        assert.equal(context[dialog].visible, true)
        vm.runInContext(click, context)
        assert.equal(calls.length, 2)
        assert.deepEqual(calls[1], calls[0])
        assert.equal(draft.text, "")
        if (method === "rateSeller") assert.equal(group.checkedButton, null)
        assert.equal(context[dialog].visible, false)
    })
}

function enabled(button, values) {
    const source = page.split('text: "' + button + '"')[1].split('onClicked:')[0]
    const match = source.match(/enabled: (.*)/)
    return match ? vm.runInNewContext(match[1], values) : true
}

test("Send only accepts a nonempty message that fits in one encrypted block", () => {
    const maximumBytes = Number(page.match(/property int maximumBytes: (\d+)/)?.[1])
    for (const [text, expected] of [["", false], ["x".repeat(470), true], ["é".repeat(236), false]]) {
        const messageTextArea = { maximumBytes, byteCount: Buffer.byteLength(text) }
        assert.equal(enabled("Send", {messageTextArea}), expected)
    }
})

test("Rate needs a selection and a comment", () => {
    for (const [checkedButton, text, expected] of [[null, "good", false], [{}, "  ", false], [{}, "good", true]]) {
        const values = {rateButtonGroup: {checkedButton}, commentTextArea: {text}}
        assert.equal(enabled("Rate", values), expected)
    }
})
