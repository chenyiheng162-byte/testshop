// A new account: make the wallet, then register, the way the first page does it.
import QtQuick 2.12

Driver {
    id: driver
    readonly property bool isNew: kind === "new"
    readonly property string file: work + "/fresh"
    steps: [
        {name: "create wallet", limit: 90000, start: function() {
            if (driver.isNew) Backend.generateWallet(Wallet, password, password, file, User, driver)
            else Wallet.createRandomWallet(password, password, file)
        }, done: function() { return driver.isNew ? driver.events.generated === 0 : Wallet.isOpened() }},
        {name: "register", limit: 90000, start: function() {
            if (driver.isNew) Backend.registerUser(Wallet, "benchfresh", User, "", driver)
            else driver.events.registered = Backend.registerUser(Wallet, "benchfresh", User, {})
        }, done: function() { return !!driver.events.registered && driver.events.registered[0] && User.logged }},
        {name: "result", settle: 100, start: function() {
            Bench.log("register result=" + JSON.stringify(driver.events.registered) + " generated=" + driver.events.generated + " logged=" + User.logged)
        }, done: function() { return true }}
    ]
}
