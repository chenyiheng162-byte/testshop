// Test data, made through the app itself. Always run with the gui-base build (its calls are synchronous).
import QtQuick 2.12

Driver {
    id: driver
    function wallet(file) {
        if (Wallet.isOpened()) Wallet.close()
        Wallet.createRandomWallet(password, password, work + "/" + file)
        if (!Wallet.isOpened()) throw "no wallet"
    }
    function register(file, name) {
        wallet(file)
        const r = Backend.registerUser(Wallet, name, User, {})
        if (!r[0]) throw "register: " + r[1]
        return {id: User.getId(), file: work + "/" + file, key: r[1]}
    }
    function item(n) {
        return User.listProduct("Bench item " + n, "Test listing number " + n, 1.0, [], "", 0, [], [], [],
                                5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])
    }
    steps: [{name: "setup", quiet: true, settle: 500, done: function() { return true }, start: function() {
        const buyer = driver.register("buyer", "benchbuyer")
        const buyerPublic = Bench.read(Bench.env("HOME") + "/.config/neroshop/keys/" + Wallet.getPrimaryAddress() + ".pub")
        const seller = driver.register("seller", "benchseller")
        const sellerPublic = Bench.read(Bench.env("HOME") + "/.config/neroshop/keys/" + Wallet.getPrimaryAddress() + ".pub")
        const sold = []
        for (let i = 0; i < 20; i++) sold.push(driver.item(i))
        for (let j = 0; j < 15; j++) User.sendMessage(buyer.id, "bench message " + j, buyerPublic)
        Wallet.close()
        const error = Backend.loginWithWalletFile(Wallet, buyer.file, password, User)
        const own = []
        for (let k = 100; k < 120; k++) own.push(driver.item(k))
        const cart = User.addToCart(sold[0], 1)
        const made = {buyer: buyer, seller: seller, sellerPublic: sellerPublic, sold: sold, own: own}
        Bench.write(driver.work + "/data.json", JSON.stringify(made))
        Bench.log("setup login=" + error + " cart=" + cart + " cartQuantity=" + User.cartQuantity + " sold=" + sold.filter(k => k).length
                  + " own=" + own.filter(k => k).length + " publicKeys=" + (buyerPublic.length > 0 && sellerPublic.length > 0))
    }}]
}
