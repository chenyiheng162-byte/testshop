// One measured file login per process. Stop the clock at the API result,
// without rounding asynchronous completions up to the next timer tick.
import QtQuick 2.12
import QtQuick.Controls 2.12

Item {
    id: driver
    readonly property var buyer: JSON.parse(Bench.read(Bench.env("NS_WORK") + "/data.json")).buyer
    readonly property bool syncLogin: Bench.env("NS_KIND") === "base"
    readonly property bool catalog: Bench.env("NS_CASE") === "catalog"
    readonly property string password: "benchpassword1"
    property int started: -1
    property int reads: 0
    property int active: 0

    function finish(error) {
        const elapsed = Bench.now() - started
        const loggedIn = error === 0 && User.logged && User.getId() === buyer.id
        const quantity = loggedIn ? User.cartQuantity : -1
        // up-main drops the missing item. Both background-login builds keep it.
        Bench.log("login " + JSON.stringify({
            ok: loggedIn && quantity === (syncLogin ? 2 : 3), total_ms: elapsed,
            error: error, quantity: quantity, catalog_started: reads, catalog_active: active
        }))
        Bench.quit()
    }

    Connections {
        target: Backend
        ignoreUnknownSignals: true
        function onFileLoginFinished(owner, loginError, messageCount) {
            if (owner === driver) driver.finish(loginError)
        }
    }

    Component.onCompleted: {
        if (catalog) pageStack.pushPage("qrc:/qml/pages/HomePage.qml", StackView.Immediate)
    }

    Timer {
        interval: 10
        repeat: true
        running: true
        onTriggered: {
            if (!DaemonManager.daemonConnected) return
            // Wait until Home has started at least five of its ten missing reads.
            // Record actual concurrency, since a local miss can return quickly.
            if (catalog && Bench.catalogStarted() < 5) return
            stop()
            driver.reads = Bench.catalogStarted()
            driver.active = Bench.catalogActive()
            Bench.log("login start")
            driver.started = Bench.now()
            if (syncLogin) driver.finish(Backend.loginWithWalletFile(Wallet, buyer.file, password, User))
            else Backend.loginWithWalletFile(Wallet, buyer.file, password, User, driver)
        }
    }
}
