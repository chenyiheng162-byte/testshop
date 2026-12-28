// Run with node tests/settings_node_test.js from the repository root.
// Exercise the JavaScript handlers without starting Qt or fetching nodes.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const source = fs.readFileSync("qml/components/NodeList.qml", "utf8");
function handler(name) {
    // The closing brace of each handler lines up with its declaration.
    const pattern = new RegExp("^([ \\t]*)" + name + "\\s*\\{([\\s\\S]*?)^\\1\\}", "m");
    const match = source.match(pattern);
    assert.ok(match, "Missing handler: " + name);
    return vm.runInContext("(function () {" + match[2] + "})", context);
}

const saved = "saved.example";
const provider = { nodes: ["first.example", { address: saved }], lastSelectedNode: saved };
const saves = [];
const listView = {
    currentIndex: -1,
    positionViewAtIndex(i) { this.position = i; }
};
const context = vm.createContext({
    WalletNodeProvider: provider, listView, ListView: { Contain: 0 },
    settingsDialog: { save() { saves.push(listView.currentIndex); } },
    index: 1,
    nodeAddressLabel: { text: "first.example" }
});
const modelRefresh = source.includes("onModelChanged: root.restoreSelection()")
if (modelRefresh) {
    context.root = context
    context.settingsDialog.nodeKey = address => address
    context.settingsDialog.lastSelectedNode = saved
    context.settingsDialog.clearCustomNode = () => {}
    context.modelData = {address: "first.example"}
}
const restore = modelRefresh ? handler("function restoreSelection\\(\\)") : handler("function onNodesUpdated\\(\\)");
context.saveSelectedNode = handler("function saveSelectedNode\\(\\)");
listView.currentItem = { saveSelectedNode: context.saveSelectedNode };

for (const [nodes, expected] of [[provider.nodes, 1], [[saved, "first.example"], 0]]) {
    provider.nodes = nodes;
    listView.model = nodes.map(node => typeof node === "string" ? {address: node} : node);
    restore();
    assert.equal(listView.currentIndex, expected);
    assert.equal(listView.position, listView.currentIndex);
    assert.deepEqual(saves, [], "Restoring a saved node must not save the form");
}

const click = handler("onClicked:");
click();
assert.deepEqual(saves, [1], "A click must still save once");
console.log("ok    node restore, refresh and click");
