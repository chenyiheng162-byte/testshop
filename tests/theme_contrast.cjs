// Evaluate the color bindings with each theme, without rendering a window.
const read = file => require('node:fs').readFileSync('qml/' + file + '.qml', 'utf8')
const vm = require('node:vm')
const style = read('components/Style')
const product = read('pages/ProductPage')
const badge = read('pages/HomePage').split('implicitWidth: 75')[1]
const dialog = read('components/ProductDialog')
const warning = dialog.split('id: productMessageArea')[1]
const wallet = read('pages/subpages/WalletPage')
const toggle = read('components/ThemeSwitch')

function luminance(color) {
    const hex = {blue: '#0000ff', black: '#000000'}[color] || color
    const [r, g, b] = hex.match(/[\da-f]{2}/gi).map(pair => {
        const c = parseInt(pair, 16) / 255
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
for (const themeName of ['DefaultLight', 'PurpleDust', 'DefaultDark']) {
    const darkTheme = themeName !== 'DefaultLight'
    const Style = {darkTheme, themeName}
    for (const [, key, color] of style.matchAll(/property string (\w+Color): "(#\w+)"/g)) Style[key] = color
    const [page, footer] = vm.runInNewContext(style.slice(style.indexOf('function getColorsFromTheme'), style.lastIndexOf('}')) + 'getColorsFromTheme()', Style)
    const ctx = {NeroshopComponents: {Style}, control: {checked: !darkTheme}, messageCode: 1,
        balanceTxColumn: {textColor: darkTheme ? '#ffffff' : '#000000'}}
    const value = expr => vm.runInNewContext(expr, ctx)
    const color = block => value(block.match(/\n +color: (.+(?:\n +[?:].+)*)/)[1])
    const check = (label, fg, bg, minimum = 4.5) => {
        const [a, b] = [fg, bg].map(luminance).sort((x, y) => x - y)
        const ratio = (b + 0.05) / (a + 0.05)
        if (!(ratio >= minimum)) process.exitCode = 1
        console.log(themeName, label, fg, bg, ratio.toFixed(2), ratio >= minimum ? 'PASS' : 'FAIL')
    }
    const panel = value(wallet.match(/property string baseColor: (.+)/)[1])
    for (const sign of ['balanceUnlockedCurrencySign', 'balanceLockedCurrencySign'])
        check(sign, color(wallet.split('id: ' + sign)[1]), panel)
    const border = value(toggle.match(/border.color: (.+)/)[1])
    check('switch', border, footer, 3)
    ctx.parent = {border: {color: border}}
    check('knob', color(toggle.split('id: foreground')[1]), footer, 3)
    ctx.parent = {color: footer}
    check('category', color(badge.split('Text {')[1]), color(badge))
    const dialogColor = color(dialog.split('background: Rectangle {')[1])
    ctx.productMessageArea = {color: color(warning)}
    ctx.parent.messageCode = 1
    check('warning', ctx.productMessageArea.color, dialogColor)
    check('triangle', color(warning.split('id: warningSign')[1]), dialogColor, 3)
    check('frame', value(warning.match(/border.color: (.+)/)[1]), dialogColor, 3)
    const grid = read('components/CatalogGrid')
    check('reviews', color(grid.split('text: qsTr(" %1").arg((starsRect.')[1]), color(grid.split('id: productBox')[1]))
    if (product.includes('objectName: "productSellerLink"')) {
        Style.isPurpleDust = themeName === "PurpleDust"
        for (const [, key, expr] of style.matchAll(/property string (surface|success|error|link|linkHover)Color: (.+)/g))
            Style[key + 'Color'] = vm.runInNewContext(expr, Style)
        const stock = product.match(/color: (.+)\n +text: productPage.stockIssue/)[1]
        for (const inStock of [true, false]) {
            ctx.productPage = {stockIssue: "", inStock}
            check(inStock ? 'in stock' : 'sold out', value(stock), Style.surfaceColor)
        }
        const link = read('components/ActionButton').match(/property color textColor: (.+(?:\n +:.+)*)/)[1]
        const variant = product.split('objectName: "productSellerLink"')[1].match(/variant: "([^"]+)"/)[1]
        Object.assign(ctx, {variant, isLink: variant === "link", enabled: true, customTextColor: {a: 0}})
        for (const hovered of [false, true]) {
            ctx.hovered = hovered
            check(hovered ? 'hover' : 'seller', value(link), Style.surfaceColor)
        }
        continue
    }
    for (const status of [true, false]) {
        ctx.status = status
        check(status ? 'in stock' : 'sold out', color(product.split('id: stockStatusText')[1]), page)
    }
    const seller = product.split('id: sellerNameText')[1]
    for (const active of [false, true]) {
        ctx.sellerMouse = {containsMouse: active, activeFocus: false}
        const hover = seller.match(/onEntered: parent.color = (.+)/)
        check(active ? 'hover' : 'seller', active && hover ? value(hover[1]) : color(seller), page)
    }
}
