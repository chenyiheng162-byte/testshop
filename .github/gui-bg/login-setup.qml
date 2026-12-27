// Run once on base before measurements. The shell adds the missing item.
import QtQuick 2.12

Timer {
    interval: 20
    repeat: true
    running: true
    readonly property string work: Bench.env("NS_WORK")
    readonly property string password: "benchpassword1"

    function register(name) {
        const path = work + "/" + name
        if (Wallet.createRandomWallet(password, password, path) !== 0 || !Wallet.isOpened())
            throw "wallet creation failed"
        const result = Backend.registerUser(Wallet, "bench" + name, User, {})
        if (!result[0] || !User.logged) throw "registration failed: " + result[1]
        return {id: User.getId(), file: path, key: result[1]}
    }

    function item(n) {
        return User.listProduct("Bench item " + n, "Test listing " + n, 1.0, [], "", 0, [], [], [],
                                5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])
    }

    onTriggered: {
        if (!DaemonManager.daemonConnected) return
        stop()
        try {
            const seller = register("seller")
            const sold = [item(1), item(2)]
            Wallet.close()
            const buyer = register("buyer")
            for (const key of sold)
                if (!key || User.addToCart(key, 1) !== 0) throw "could not add listing"
            if (User.cartQuantity !== 2) throw "wrong cart quantity"
            Wallet.close()
            Bench.write(work + "/data.json", JSON.stringify({buyer: buyer, seller: seller, sold: sold}))
            Bench.log("setup ok")
        } catch (e) {
            Bench.log("setup failed " + e)
        }
        Bench.quit()
    }
}
