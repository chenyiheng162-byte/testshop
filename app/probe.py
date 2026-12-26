"""Test only: adds a Timer to main.qml that opens the catalog page and prints the state of its model and bar."""
import sys, pathlib
p = pathlib.Path(sys.argv[1]); s = p.read_text()
end = s.rindex('\n}\n') # the end of the ApplicationWindow; comments follow
timer = '''
    Timer {
        interval: 500; running: true; repeat: true
        property int ticks: 0
        function find(item) {
            if(item.firstButton !== undefined && item.numberField !== undefined) return item
            for(let i = 0; i < item.children.length; i++) { const r = find(item.children[i]); if(r) return r }
            return null
        }
        function view(item, m) {
            if(item.model === m && item.contentY !== undefined && item.visible) return item
            for(let i = 0; i < item.children.length; i++) { const r = view(item.children[i], m); if(r) return r }
            return null
        }
        function at(item) { const p = item.mapToGlobal(item.width / 2, item.height / 2); return [Math.round(p.x), Math.round(p.y)] }
        onTriggered: {
            if(++ticks === 10) {
                // The catalog is only reachable after logging in: register a throwaway wallet, as the first page does
                console.log("wallet", Wallet.createRandomWallet("test", "test", neroshopDefaultWalletDirPath + "/probe"))
                console.log("register", JSON.stringify(Backend.registerUser(Wallet, "probe", User, {})).slice(0, 80))
                pageStack.pushPage("qrc:/qml/pages/HomePage.qml", StackView.Immediate)
            }
            if(ticks === 20) pageStack.pushPageWithProperties("qrc:/qml/pages/CatalogPage.qml", {"searchTerm": ""}, StackView.Immediate)
            const page = pageStack.currentItem
            if(ticks <= 20 || !page || !page.model || page.model.total === undefined) return
            const m = page.model, bar = find(page)
            let names = []
            const v = view(page, m)
            for(let i = 0; i < m.count; i++) names.push(m.get(i).product_name)
            console.log("PROBE " + JSON.stringify({page: m.page, pages: m.pageCount, total: m.total, count: m.count, names: names,
                view: v.cellWidth !== undefined ? "grid" : "list", atStart: v.atYBeginning, atEnd: v.atYEnd, viewH: v.height, contentH: v.contentHeight, viewAt: at(v),
                bar: bar.visible, text: bar.numberField.text, prevOn: bar.firstButton.enabled, nextOn: bar.secondButton.enabled,
                prev: at(bar.firstButton), next: at(bar.secondButton), field: at(bar.numberField)}))
        }
    }
}
'''
p.write_text(s[:end + 1] + timer + s[end + 3:])
