import QtQuick 2.12
import QtQuick.Window 2.12
import "../components/ListingData.js" as ListingData
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
import FontAwesome 1.0
import neroshop.Enums 1.0
import neroshop.ListingsModel 1.0
import "../components" as NeroshopComponents
import "../components/PriceFormat.js" as PriceFormat

Page {
    id: homePage
    title: qsTr("Home")
    background: Rectangle {
        color: "transparent"
    }

    readonly property string preferredFiat: PriceFormat.preferredFiat(
        Settings.getString("preferred_currency"),
        (typeof settingsDialog !== "undefined" && settingsDialog && settingsDialog.currency) ? settingsDialog.currency.currentText : "USD",
        Backend
    )
    readonly property bool hideNsfwFlag: (typeof settingsDialog !== "undefined" && settingsDialog) ? Boolean(settingsDialog.hideNsfwProducts) : true
    readonly property bool hideIllicitFlag: (typeof settingsDialog !== "undefined" && settingsDialog) ? Boolean(settingsDialog.hideIllicitProducts) : true

    property bool showAllCategories: false
    readonly property var focusedItem: Window.window ? Window.window.activeFocusItem : null
    onFocusedItemChanged: ListingData.reveal(homeFlickable, focusedItem)

    function openCatalog(props) {
        if (typeof navBar !== "undefined" && navBar) navBar.uncheckAllButtons()
        pageStack.pushPageWithProperties("qrc:/qml/pages/CatalogPage.qml", props || ({}), StackView.Immediate)
    }

    function openProduct(item) {
        if (!item) return
        if (typeof navBar !== "undefined" && navBar) navBar.uncheckAllButtons()
        pageStack.pushPageWithProperties("qrc:/qml/pages/ProductPage.qml", { "model": item })
    }

    function categoryIcon(name) {
        const lower = String(name || "").toLowerCase()
        if (lower.indexOf("tool") !== -1 || lower.indexOf("industrial") !== -1) return FontAwesome.cog
        if (lower.indexOf("electronic") !== -1) return FontAwesome.desktop
        if (lower.indexOf("home") !== -1 || lower.indexOf("furniture") !== -1 || lower.indexOf("real estate") !== -1) return FontAwesome.house
        if (lower.indexOf("garden") !== -1 || lower.indexOf("food") !== -1) return FontAwesome.seedling
        if (lower.indexOf("digital") !== -1) return FontAwesome.bolt
        if (lower.indexOf("service") !== -1) return FontAwesome.handshake
        if (lower.indexOf("book") !== -1 || lower.indexOf("stationery") !== -1) return FontAwesome.pen
        if (lower.indexOf("luggage") !== -1 || lower.indexOf("travel") !== -1) return FontAwesome.globe
        if (lower.indexOf("motor") !== -1 || lower.indexOf("auto") !== -1) return FontAwesome.truck
        if (lower.indexOf("apparel") !== -1 || lower.indexOf("art") !== -1) return FontAwesome.tags
        if (lower.indexOf("beauty") !== -1 || lower.indexOf("pet") !== -1) return FontAwesome.heart
        if (lower.indexOf("music") !== -1) return FontAwesome.volume
        if (lower.indexOf("weapon") !== -1) return FontAwesome.shield
        return FontAwesome.tag
    }

    ListingsModel {
        id: recentModel
        // Leave room for the category shortcuts on shorter windows.
        limit: mainColumn.cardCols * (homePage.height >= 760 ? 2 : 1)
        sorting: Enum.Sorting.SortByMostRecent
        hideNsfw: homePage.hideNsfwFlag
        hideIllicit: homePage.hideIllicitFlag
    }

    Timer {
        interval: 4000
        repeat: true
        running: homePage.visible
        onTriggered: if (recentModel.refreshIndex()) ++homePage.indexRevision
    }

    property int indexRevision: 0
    readonly property var categoryData: categoriesForIndex(indexRevision)
    function categoriesForIndex(revision) {
        const raw = Backend.getCategoryList(false) || []
        let active = []
        let empty = []
        for (let i = 0; i < raw.length; ++i) {
            const c = raw[i]
            if (!c || !c.name || c.id == null) continue
            const cnt = Backend.getCategoryProductCount(c.id)
            const obj = { id: c.id, name: ListingData.text(c.name, 80), count: cnt }
            if (cnt > 0) active.push(obj)
            else empty.push(obj)
        }
        active.sort(function(a, b) { return b.count - a.count })
        return {
            activeCount: active.length,
            totalCount: active.length + empty.length,
            displayed: (showAllCategories || active.length === 0) ? active.concat(empty) : active
        }
    }

    Flickable {
        id: homeFlickable
        anchors.fill: parent
        contentWidth: width
        contentHeight: mainColumn.height + 36
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: mainColumn
            readonly property real targetWidth: Math.min(homeFlickable.width - 36, 1220)
            readonly property bool narrow: targetWidth < 960
            readonly property int cardCols: targetWidth >= 1040 ? 4 : (targetWidth >= 680 ? 3 : 2)
            readonly property int catCols: cardCols

            x: Math.round((homeFlickable.width - targetWidth) / 2)
            y: 12
            width: targetWidth
            spacing: 12

            NeroshopComponents.Banner {
                id: homeBanner
                objectName: "homeBanner"
                Layout.fillWidth: true
                Layout.preferredHeight: mainColumn.narrow ? 112 : 126
                rotationInterval: 6000

                // Slide 1: Official Welcome Banner
                NeroshopComponents.BannerItem {
                    Accessible.role: Accessible.Graphic
                    Accessible.name: qsTr("Welcome to neroshop. Buy and sell with Monero")

                    Rectangle {
                        anchors.fill: parent
                        color: "#2b2340"

                        Image {
                            anchors.fill: parent
                            source: "qrc:/assets/images/banners/welcome.png"
                            fillMode: Image.PreserveAspectCrop
                            mipmap: true
                        }
                    }
                }

                // Slide 2: Monero Escrow & Privacy
                NeroshopComponents.BannerItem {
                    Accessible.role: Accessible.Graphic
                    Accessible.name: qsTr("Private Monero commerce with multisig escrow protection")

                    Rectangle {
                        anchors.fill: parent
                        color: "#221d33"

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 56
                            anchors.rightMargin: 56
                            spacing: 24

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 5
                                Text {
                                    text: qsTr("Private Monero Commerce")
                                    textFormat: Text.PlainText
                                    font.bold: true
                                    font.pointSize: mainColumn.narrow ? 15 : 18
                                    color: "#ffffff"
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Pay with XMR and protect purchases with 2-of-3 multisig escrow.")
                                    textFormat: Text.PlainText
                                    wrapMode: Text.WordWrap
                                    font.pointSize: 10
                                    color: "#cfc8e4"
                                }
                            }

                            NeroshopComponents.ActionButton {
                                variant: "primary"
                                compact: true
                                text: qsTr("Browse catalog")
                                onClicked: homePage.openCatalog({})
                            }
                        }
                    }
                }

                // Slide 3: Peer-to-Peer Marketplace
                NeroshopComponents.BannerItem {
                    Accessible.role: Accessible.Graphic
                    Accessible.name: qsTr("Decentralized peer-to-peer marketplace with no middleman fees")

                    Rectangle {
                        anchors.fill: parent
                        color: "#1e2433"

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 56
                            anchors.rightMargin: 56
                            spacing: 24

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 5
                                Text {
                                    text: qsTr("Peer-to-Peer Marketplace")
                                    textFormat: Text.PlainText
                                    font.bold: true
                                    font.pointSize: mainColumn.narrow ? 15 : 18
                                    color: "#ffffff"
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Listings sync directly across network peers with zero platform listing fees.")
                                    textFormat: Text.PlainText
                                    wrapMode: Text.WordWrap
                                    font.pointSize: 10
                                    color: "#c6d0e4"
                                }
                            }

                            NeroshopComponents.ActionButton {
                                variant: "primary"
                                compact: true
                                text: qsTr("Explore listings")
                                onClicked: homePage.openCatalog({})
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Text {
                        text: FontAwesome.clock
                        Accessible.ignored: true
                        font.family: FontAwesome.fontFamilySolid
                        font.weight: Font.Black
                        font.pixelSize: 13
                        color: NeroshopComponents.Style.neroshopPurpleTintedColor
                    }
                    Text {
                        text: qsTr("Recently added")
                        textFormat: Text.PlainText
                        font.bold: true
                        font.pointSize: 13
                        color: NeroshopComponents.Style.textColor
                        Accessible.role: Accessible.Heading
                    }
                    Item { Layout.fillWidth: true }
                    NeroshopComponents.ActionButton {
                        variant: "link"
                        fontPointSize: 9.5
                        text: qsTr("Browse all →")
                        Accessible.name: qsTr("Browse all recently added listings")
                        onClicked: homePage.openCatalog({})
                    }
                }

                GridLayout {
                    visible: recentModel.count > 0
                    Layout.fillWidth: true
                    columns: mainColumn.cardCols
                    columnSpacing: 12
                    rowSpacing: 12

                    Repeater {
                        id: recentRepeater
                        model: recentModel
                        delegate: NeroshopComponents.ListingCard {
                            Layout.alignment: Qt.AlignLeft
                            Layout.preferredWidth: Math.floor((mainColumn.targetWidth - 12 * (mainColumn.cardCols - 1)) / mainColumn.cardCols)
                            listing: modelData
                            ratings: model.ratings
                            preferredFiat: homePage.preferredFiat
                            compact: true
                            onOpenProduct: function(item) { homePage.openProduct(item) }
                        }
                    }
                }

                NeroshopComponents.SectionCard {
                    visible: recentModel.count === 0
                    Layout.fillWidth: true
                    cardPadding: 18
                    Text {
                        Layout.fillWidth: true
                        horizontalAlignment: Text.AlignHCenter
                        text: qsTr("No recent listings synced yet. Listings appear automatically as peers announce them.")
                        textFormat: Text.PlainText
                        wrapMode: Text.WordWrap
                        font.pointSize: 9.5
                        color: NeroshopComponents.Style.mutedTextColor
                    }
                }
            }

            ColumnLayout {
                visible: homePage.categoryData.totalCount > 0
                Layout.fillWidth: true
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8

                    Text {
                        text: FontAwesome.tags
                        Accessible.ignored: true
                        font.family: FontAwesome.fontFamilySolid
                        font.weight: Font.Black
                        font.pixelSize: 13
                        color: NeroshopComponents.Style.neroshopPurpleTintedColor
                    }
                    Text {
                        text: qsTr("Categories")
                        textFormat: Text.PlainText
                        font.bold: true
                        font.pointSize: 13
                        color: NeroshopComponents.Style.textColor
                        Accessible.role: Accessible.Heading
                    }
                    Text {
                        visible: homePage.categoryData.activeCount > 0
                        text: qsTr("· %1 with indexed listings").arg(homePage.categoryData.activeCount)
                        textFormat: Text.PlainText
                        font.pointSize: 9
                        color: NeroshopComponents.Style.mutedTextColor
                    }
                    Item { Layout.fillWidth: true }
                    NeroshopComponents.ActionButton {
                        visible: homePage.categoryData.totalCount > homePage.categoryData.activeCount && homePage.categoryData.activeCount > 0
                        variant: "link"
                        fontPointSize: 9
                        text: homePage.showAllCategories
                            ? qsTr("Show populated only")
                            : qsTr("Show all (%1)").arg(homePage.categoryData.totalCount)
                        onClicked: homePage.showAllCategories = !homePage.showAllCategories
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: mainColumn.catCols
                    columnSpacing: 10
                    rowSpacing: 8

                    Repeater {
                        id: categoryRepeater
                        model: homePage.categoryData.displayed
                        delegate: Rectangle {
                            id: categoryTile
                            readonly property int listingCount: modelData.count
                            readonly property bool hasListings: listingCount > 0
                            readonly property bool tileFocused: catMouse.activeFocus
                            readonly property bool tileHovered: catMouse.containsMouse

                            Layout.fillWidth: true
                            Layout.preferredWidth: Math.floor((mainColumn.targetWidth - 10 * (mainColumn.catCols - 1)) / mainColumn.catCols)
                            implicitHeight: 52
                            radius: 6
                            color: NeroshopComponents.Style.surfaceColor
                            border.color: tileFocused
                                ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                                : (tileHovered ? NeroshopComponents.Style.linkColor : NeroshopComponents.Style.borderColor)
                            border.width: tileFocused ? 2 : 1
                            opacity: hasListings ? 1.0 : 0.65

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 10
                                anchors.rightMargin: 10
                                spacing: 10

                                Rectangle {
                                    Layout.preferredWidth: 34
                                    Layout.preferredHeight: 34
                                    radius: 5
                                    color: NeroshopComponents.Style.surfaceAltColor
                                    border.color: NeroshopComponents.Style.subtleBorderColor
                                    Text {
                                        anchors.centerIn: parent
                                        text: homePage.categoryIcon(modelData.name)
                                        Accessible.ignored: true
                                        font.family: FontAwesome.fontFamilySolid
                                        font.weight: Font.Black
                                        font.pixelSize: 14
                                        color: categoryTile.hasListings
                                            ? NeroshopComponents.Style.neroshopPurpleTintedColor
                                            : NeroshopComponents.Style.mutedTextColor
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    spacing: 1

                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.name
                                        textFormat: Text.PlainText
                                        font.bold: true
                                        font.pointSize: 9.5
                                        color: NeroshopComponents.Style.textColor
                                        elide: Text.ElideRight
                                        maximumLineCount: 1
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: categoryTile.listingCount === 1
                                            ? qsTr("1 listing")
                                            : (categoryTile.listingCount > 1
                                                ? qsTr("%1 listings").arg(categoryTile.listingCount)
                                                : qsTr("No listings"))
                                        textFormat: Text.PlainText
                                        font.pointSize: 8.5
                                        color: NeroshopComponents.Style.mutedTextColor
                                        elide: Text.ElideRight
                                    }
                                }

                                Text {
                                    visible: categoryTile.hasListings
                                    text: FontAwesome.angleRight
                                    Accessible.ignored: true
                                    font.family: FontAwesome.fontFamilySolid
                                    font.weight: Font.Black
                                    font.pixelSize: 12
                                    color: categoryTile.tileHovered ? NeroshopComponents.Style.linkColor : NeroshopComponents.Style.mutedTextColor
                                }
                            }

                            MouseArea {
                                id: catMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                activeFocusOnTab: true
                                cursorShape: Qt.PointingHandCursor
                                Accessible.role: Accessible.Button
                                Accessible.name: qsTr("%1, %2 listings").arg(modelData.name).arg(categoryTile.listingCount)
                                Accessible.onPressAction: activate()
                                Keys.onSpacePressed: if (!event.isAutoRepeat) activate()
                                Keys.onReturnPressed: if (!event.isAutoRepeat) activate()
                                Keys.onEnterPressed: if (!event.isAutoRepeat) activate()
                                onClicked: activate()
                                function activate() {
                                    homePage.openCatalog({ "categoryId": modelData.id })
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
