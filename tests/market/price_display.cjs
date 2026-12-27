const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const read = file => fs.readFileSync('qml/' + file + '.qml', 'utf8')
let rate = 0
const quote = {CurrencyExchangeRatesProvider: {reevaluate: 42, getPrice: () => rate}}
vm.runInNewContext(read('components/CurrencyExchangeRates').split('QtObject {')[1].trim().slice(0,-1), quote)
const Backend = {getCurrencyDecimals: c => c === 'XMR' ? 12 : 2, getCurrencySign: () => '$'}
function prices(file, currency, price, mode) {
    const source = read(file)
    const modelData = {currency,price}
    const env = vm.createContext({modelData, productPage:{model:modelData}, Backend,
        CurrencyExchangeRates: quote, settingsDialog:{catalogPriceBox:{currentIndex:mode}}})
    vm.runInContext('function qsTr(s) {return s}; String.prototype.arg = function(v) {return this.replace(/%[0-9]/, v)}', env)
    const fields = ['priceMonero','priceFiat']
    const blocks = fields.map(id => source.split('id: '+id)[1].split(/\n\s*readOnly:/)[0])
    for (const [i,block] of blocks.entries()) {
        const field = env[fields[i]] = {}
        for (const match of block.matchAll(/readonly property (?:string|var) (\w+): (.+)/g)) {
            field[match[1]] = env[match[1]] = vm.runInContext(match[2],env)
        }
        const text = block.match(/\btext: (\{[\s\S]*?\n\s*\}\s*\n\s*color:|[^\n]+)/)[1]
        const code = text.startsWith('{') ? '(function()' + text.split(/\s*color:$/)[0] + ')()' : text
        field.text = vm.runInContext(code,env)
    }
    return fields.map((name,i) => {
        const visible = blocks[i].match(/^\s*visible: (.+)/m)
        Object.assign(env,env[name])
        return !visible || vm.runInContext(visible[1],env) ? env[name].text : null
    })
}
const grid = 'components/CatalogGrid'
const details = 'pages/ProductPage'
for (const missing of [0, -1, Infinity, NaN]) {
    rate = missing
    for (const mode of [0,1,2]) {
        assert.deepEqual(prices(grid, 'USD', 50, mode), [null, '$50.00 USD'])
        assert.deepEqual(prices(grid, 'XMR', 0.25, mode), ['0.250000000000', null])
    }
    assert.deepEqual(prices(details, 'USD', 50), ['Rate unavailable', '$50.00 USD'])
    assert.deepEqual(prices(details, 'XMR', 0.25), ['0.250000000000', 'Rate unavailable'])
}
assert.deepEqual(prices(grid, 'USD', 0, 0), ['0.000000000000', '$0.00 USD'])
rate = 200
for (const [currency,amount] of [['USD',50],['XMR',0.25],['xmr',0.25],['usd',50]]) {
    assert.deepEqual(prices(details,currency,amount), ['0.250000000000','$50.00 USD'])
    assert.deepEqual(prices(grid,currency,amount,1), [null, '$50.00 USD'])
    assert.deepEqual(prices(grid,currency,amount,2), ['0.250000000000',null])
}

// The footer quotes one XMR and the transaction row always has a native amount.
function footerAndHistory() {
    const footer = read('main').split('id: priceDisplayText')[1]
    const wallet = read('pages/subpages/WalletPage').split('text: "2024-01-01 00:00"')[1]
    const env = vm.createContext({Wallet:{opened:true}, Backend, FontAwesome:{monero:'M'},
        currency:'USD', priceDisplayText:{currency:'USD'}, CurrencyExchangeRates:quote,
        modelData:{is_incoming:true,amount:0.25}})
    vm.runInContext('function qsTr(s) {return s}; String.prototype.arg = function(v) {return this.replace(/%[0-9]/, v)}',env)
    const evaluate = expression => vm.runInContext(expression,env)
    env.price = evaluate(footer.match(/property double price: (.+)/)[1])
    const converted = wallet.match(/property var convertedAmount: (.+)/)
    if (converted) env.convertedAmount = evaluate(converted[1])
    return [evaluate(footer.match(/\btext: (.+)/)[1]), evaluate(wallet.match(/\btext: (.+getCurrencySign.+)/)[1])]
}
rate = 0
assert.deepEqual(footerAndHistory(), ['Rate unavailable',''])
rate = 200
assert.deepEqual(footerAndHistory(), ['M  $200.00','+ $50 USD'])
