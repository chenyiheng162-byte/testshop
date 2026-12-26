// Two accounts and a few listings with pictures, made through the app's own calls.
import QtQuick 2.12

Driver {
    id: driver
    function wallet(file) {
        if (Wallet.isOpened()) Wallet.close()
        Wallet.createRandomWallet(password, password, work + "/" + file)
        if (!Wallet.isOpened()) throw "no wallet"
    }
    function register(file, name, avatarFile) {
        wallet(file)
        const avatar = avatarFile ? Backend.uploadImageToObject(avatarFile, 0) : {}
        const r = Backend.registerUser(Wallet, name, User, avatar)
        if (!r[0]) throw "register: " + r[1]
        if (avatarFile) Backend.saveAvatarImage(avatarFile, r[1])
        return {id: User.getId(), file: work + "/" + file, key: r[1], address: Wallet.getPrimaryAddress()}
    }
    function item(n, name) {
        const images = []
        const files = [work + "/img/p" + n + "a.png", work + "/img/p" + n + "b.jpg"]
        for (let i = 0; i < files.length; i++) images.push(Backend.uploadImageToObject(files[i], i))
        const key = User.listProduct(name, "Test listing " + n, 1.0, [], "", 0, [], [], images,
                                     5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])
        if (!key) return ""
        Backend.saveProductThumbnail(files[0], key)
        for (let i = 0; i < files.length; i++) Backend.saveProductImage(files[i], key)
        return key
    }
    steps: [{name: "setup", wait: 500, run: function() {
        if (Bench.env("NS_NETWORK")) Wallet.setNetworkTypeByString(Bench.env("NS_NETWORK"))
        const buyer = driver.register("buyer", "benchbuyer", "")
        const buyerPublic = Bench.read(Bench.env("HOME") + "/.config/neroshop/keys/" + Wallet.getPrimaryAddress() + ".pub")
        const seller = driver.register("seller", "benchseller", work + "/img/avatar.png")
        const sold = []
        const names = ["Blue ceramic mug", "Wool scarf", "Paper notebook", "USB cable"]
        for (let i = 0; i < 4; i++) sold.push(driver.item(i, names[i]))
        for (let j = 0; j < 2; j++) User.sendMessage(buyer.id, "Hello " + j, buyerPublic)
        Wallet.close()
        const error = Backend.loginWithWalletFile(Wallet, buyer.file, password, User)
        const own = [driver.item(4, "Green tea tin")]
        User.addToCart(sold[0], 1)
        Bench.write(driver.work + "/data.json", JSON.stringify({buyer: buyer, seller: seller, sold: sold, own: own}))
        driver.check(error === 0 && sold.every(k => k) && own[0], "setup accounts and listings, login=" + error)
    }}]
}
