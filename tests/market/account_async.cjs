// node tests/market/account_async.cjs
// Exercise the MainPage handlers as JavaScript, with late replies from a fake backend.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const source = fs.readFileSync('qml/pages/MainPage.qml', 'utf8')

function fixture() {
    const calls = [], effects = []
    const Backend = {accountBusy: false, urlToLocalFile: path => path}
    for (const name of ['loginWithWalletFile', 'loginWithMnemonic', 'registerUser', 'generateWallet']) {
        Backend[name] = (...args) => {
            calls.push([name, ...args])
            Backend.accountBusy = true
        }
    }
    const ctx = vm.createContext({
        Backend, calls, effects, mainPage: {}, loginButton: {}, navBar: {},
        User: {}, Wallet: {isOpened() { assert.equal(Backend.accountBusy, false); return true }, getSeedList: () => ['word']},
        Enum: {LoginError: {Ok: 0, WrongPassword: 1, WalletIsOpenedByAnotherProgram: 4, WalletBadNetworkType: 6,
                            WalletBadWalletType: 8, WalletInvalidMnemonic: 9, DaemonIsNotConnected: 100, UserNotFound: 200},
               WalletError: {Ok: 0, AlreadyExists: 3}},
        StackView: {Immediate: 1}, pageStack: {pushPage: path => effects.push(path)},
        settingsDialog: {save: () => effects.push('save')}, syncDelayTimer: {start: () => effects.push('sync')},
        messageBox: {open() { effects.push(this.text) }}, rememberWalletCheckBox: {checked: true},
        walletRestoreStack: {currentIndex: 0}, walletFileField: {text: 'file.keys'},
        walletPasswordRestoreField: {text: 'test-password'}, seedInput: {text: 'test seed'},
        walletRestoreHeightField: {text: '123'}, optNameField: {text: 'user'},
        avatarImage: {status: 0, source: ''}, Image: {Ready: 1},
        walletFolderDialog: {folder: '/example'}, walletNameField: {text: 'file'},
        walletPasswordField: {acceptableInput: true, text: 'test-password'},
        walletPasswordConfirmField: {text: 'test-password'}, walletMessageArea: {}, seedMessageArea: {},
        walletGenerationCount: 0, walletSeedRepeater: {count: 1}
    })
    vm.runInContext('function qsTr(s) { return s }; String.prototype.arg = function(a) { return this.replace("%1", a) }', ctx)
    for (const name of ['activate', 'finishWalletSync', 'registerWallet', 'generateWalletKeys', 'finishFileLogin',
                        'finishSeedLogin', 'finishGeneration', 'finishRegistration']) {
        const fn = source.match(new RegExp('^([ \\t]*)function ' + name + '\\([^)]*\\)\\s*\\{[\\s\\S]*?^\\1\\}', 'm'))
        if (fn) vm.runInContext(fn[0], ctx)
    }
    for (const name of ['finishFileLogin', 'finishSeedLogin']) ctx.loginButton[name] = ctx[name]
    for (const name of ['finishGeneration', 'finishRegistration']) ctx.mainPage[name] = ctx[name]
    ctx.deliver = (signal, args, owner = ctx.mainPage) => {
        const body = source.match(new RegExp('function on' + signal + 'Finished\\([^)]*\\)\\s*\\{([^}]*)\\}'))
        assert.ok(body, signal)
        Object.assign(ctx, args, {owner})
        vm.runInContext(body[1], ctx)
    }
    return ctx
}

// A late connect result after signing out must not restart the sync timer.
{
    const f = fixture()
    f.User.logged = false
    f.settingsDialog.moneroNodeType = 1
    f.settingsDialog.moneroNodeAddress = 'localhost'
    f.syncDelayTimer.restart = () => f.effects.push('retry')
    f.finishWalletSync(false, false, 'localhost')
    assert.deepEqual(f.effects, [])
}

const home = 'qrc:/qml/pages/HomePage.qml'
for (const seed of [false, true]) {
    const f = fixture()
    f.walletRestoreStack.currentIndex = Number(seed)
    const input = seed ? f.seedInput : f.walletFileField
    const saved = input.text
    input.text = ''
    f.activate()
    assert.deepEqual(f.effects.splice(0), [seed ? 'No seed phrase was entered' : 'Wallet path must be specified'])
    assert.equal(f.calls.length, 0)
    input.text = saved
    f.activate()
    f.activate() // A second Return before the first request completes
    assert.deepEqual(f.effects, [], 'No result, navigation or sync before a reply')
    assert.equal(f.calls.length, 1)
    assert.deepEqual(f.calls[0].slice(0, 4), seed
        ? ['loginWithMnemonic', f.Wallet, saved, 123]
        : ['loginWithWalletFile', f.Wallet, saved, 'test-password'])
    const signal = seed ? 'SeedLogin' : 'FileLogin'
    f.deliver(signal, {loginError: 0, messageCount: 17}, {})
    assert.deepEqual(f.effects, [], 'Ignore results intended for a different page')
    f.Backend.accountBusy = false
    f.deliver(signal, {loginError: seed ? f.Enum.LoginError.WalletInvalidMnemonic : f.Enum.LoginError.WrongPassword})
    assert.deepEqual(f.effects.splice(0), [seed ? 'Invalid mnemonic' : 'Invalid password'])
    f.activate()
    assert.equal(f.calls.length, 2)
    f.Backend.accountBusy = false
    f.deliver(signal, {loginError: f.Enum.LoginError.Ok, messageCount: 17})
    if (!seed) assert.equal(f.navBar.messageCounterText, 17)
    assert.deepEqual(f.effects, seed ? ['sync', home] : ['save', 'sync', home])
}

{
    const f = fixture()
    f.registerWallet()
    f.registerWallet()
    assert.equal(f.calls.length, 1)
    assert.equal(f.calls[0][0], 'registerUser')
    assert.deepEqual(f.effects, [])
    f.Backend.accountBusy = false
    f.deliver('Registration', {registerResult: [false, 'test error']})
    assert.deepEqual(f.effects.splice(0), ['test error'])
    f.registerWallet()
    f.Backend.accountBusy = false
    f.deliver('Registration', {registerResult: [true, 'profile']})
    assert.deepEqual(f.effects, [home, 'sync'])
}

{
    const f = fixture()
    f.generateWalletKeys()
    f.generateWalletKeys()
    assert.equal(f.calls.length, 1)
    assert.equal(f.calls[0][0], 'generateWallet')
    assert.equal(f.walletGenerationCount, 0)
    f.Backend.accountBusy = false
    f.deliver('Generation', {walletError: 3, path: '/example/file', seedWords: []})
    assert.equal(f.walletMessageArea.text, 'A wallet file with the same name already exists')
    assert.equal(f.walletGenerationCount, 0)
    f.generateWalletKeys()
    f.Backend.accountBusy = false
    f.deliver('Generation', {walletError: 0, path: '/example/file', seedWords: ['word']})
    assert.deepEqual(f.walletSeedRepeater.model, ['word'])
    assert.equal(f.walletGenerationCount, 1)
    assert.equal(f.walletPasswordField.text, '')
    assert.equal(f.walletPasswordConfirmField.text, '')
}

{
    const f = fixture()
    f.User.logged = true
    f.activate()
    f.registerWallet()
    f.generateWalletKeys()
    assert.deepEqual(f.calls, [], 'No account request after sign-in')
}

{
    const ctx = vm.createContext({networkMonitor: {}, peerCounterText: {text: '0'}})
    const main = fs.readFileSync('qml/main.qml', 'utf8')
    const fn = main.match(/^([ \t]*)function onNetworkStatusReady\(status\)\s*\{[\s\S]*?^\1\}/m)
    vm.runInContext(fn[0], ctx)
    ctx.onNetworkStatusReady({connected_peers: 3})
    assert.equal(Number(ctx.peerCounterText.text), 3)
    ctx.onNetworkStatusReady({})
    assert.equal(Number(ctx.peerCounterText.text), 0, 'A timeout clears the old peer counter')
}


// Leaving the StackView can hide the page without destroying it.
{
    const left = []
    const mainPage = {}
    const Backend = {accountBusy: true, leaveAccountPage: owner => left.push(owner)}
    const handler = source.match(/^\s*onVisibleChanged: (.+)$/m)[1]
    for (const visible of [true, false, true])
        vm.runInNewContext(handler, {mainPage, Backend, visible})
    assert.deepEqual(left, [mainPage])
}
