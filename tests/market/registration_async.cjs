// node tests/market/registration_async.cjs
// Exercise the MainPage handlers as JavaScript, with late replies from a fake backend.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const source = fs.readFileSync('qml/pages/MainPage.qml', 'utf8')
assert.ok(!source.includes("let register_result = Backend.registerUser("), "synchronous call remains: let register_result = Backend.registerUser(")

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
    for (const name of ['activate', 'registerWallet', 'generateWalletKeys', 'finishFileLogin',
                        'finishSeedLogin', 'finishGeneration', 'finishRegistration']) {
        const fn = source.match(new RegExp('^([ \\t]*)function ' + name + '\\([^)]*\\)\\s*\\{[\\s\\S]*?^\\1\\}', 'm'))
        if (fn) vm.runInContext(fn[0], ctx)
    }
    for (const name of ['finishFileLogin', 'finishSeedLogin']) ctx.loginButton[name] = ctx[name]
    for (const name of ['finishGeneration', 'finishRegistration']) ctx.mainPage[name] = ctx[name]
    ctx.deliver = (signal, args, owner = ctx.mainPage) => {
        const body = source.match(new RegExp('on' + signal + 'Finished:\\s*\\{([^}]*)\\}'))
        assert.ok(body, signal)
        Object.assign(ctx, args, {owner})
        vm.runInContext(body[1], ctx)
    }
    return ctx
}

const home = 'qrc:/qml/pages/HomePage.qml'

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

// A previously selected avatar can become unreadable before the job starts.
const backend = fs.readFileSync('src/gui/backend.cpp', 'utf8')
const guard = backend.match(/if \((avatar\.isEmpty\(\)[^\n]*)\)\s*return \{false, "Could not read the selected avatar"/)
assert.ok(guard)
for (const [width, height, reject] of [[32, 32, false], [0, 0, true], [32, -1, true]]) {
    const avatar = {isEmpty: () => false, width: {toInt: () => width}, height: {toInt: () => height}}
    assert.equal(vm.runInNewContext(guard[1], {avatar}), reject)
}
