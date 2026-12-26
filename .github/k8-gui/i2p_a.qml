// Publisher: a normal GUI started with --i2p-images lists pictures and stays up.
import QtQuick 2.12

Driver {
    id: driver
    readonly property var made: loadData()
    steps: [{name: "wait for SAM", wait: 180000, limit: 200000},
        {name: "publish", run: function() {
            driver.check(Backend.loginWithWalletFile(Wallet, made.seller.file, password, User) === 0, "seller login")
            const files = [work + "/img/p5a.png", work + "/img/p5b.jpg"]
            const images = files.map((f, i) => Backend.uploadImageToObject(f, i))
            const key = User.listProduct("Over I2P", "Sent over I2P", 1.0, [], "", 0, [], [], images,
                                         5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])
            driver.check(!!key, "published " + key)
            Bench.write(work + "/published", key)
        }},
        {name: "serve", until: function() { return Bench.exists(work + "/done") }, limit: 1500000}]
}
