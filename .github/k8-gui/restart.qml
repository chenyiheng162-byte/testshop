// A second start of the same profile: the saved language must come back.
import QtQuick 2.12

Driver {
    id: driver
    readonly property string expect: Bench.env("NS_EXPECT")
    steps: [{name: "restart", after: function() {
        driver.check(Languages.code === expect, "after restart " + Languages.code + " expected " + expect)
        Bench.shot("restart-" + expect + "-" + Bench.env("NS_TAG"))
        if (Bench.env("NS_NEXT")) {
            const i = ["en", "zh_CN", "ja_JP"].indexOf(Bench.env("NS_NEXT"))
            settingsDialog.language.currentIndex = i
            settingsDialog.language.activated(i)
        }
    }}, {name: "let it be saved", wait: 4000}]
}
