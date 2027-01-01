import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
import FontAwesome 1.0
import "." as NeroshopComponents
import "ListingData.js" as ListingData

FocusScope {
    id: root
    property var listing: null
    property var ratings: []
    property string preferredFiat: "USD"
    property bool compact: false
    property bool hideDetails: false
    property bool centered: false
    property int priceMode: 0
    signal openProduct(var item)

    readonly property var item: listing || ({})
    readonly property string listingKey: String(item.key || "")
    readonly property string productName: ListingData.text(item.product_name, 160) || qsTr("Untitled listing")
    readonly property string sellerDisplay: ListingData.seller(item, Backend)
    readonly property bool outOfStock: item.quantity === 0
    readonly property string conditionText: ListingData.text(item.condition, 32)
    readonly property real avgStars: Backend.getProductAverageStars(ratings || [])
    readonly property int ratingsCount: Backend.getProductStarCount(ratings || [])
    readonly property bool cardHovered: cardMouse.containsMouse
    readonly property bool cardFocused: cardMouse.activeFocus

    property bool favorited: false
    function refreshFavorite() {
        favorited = Boolean(User.logged && listingKey.length > 0 && User.hasFavorited(listingKey))
    }
    onListingKeyChanged: refreshFavorite()
    Component.onCompleted: refreshFavorite()
    Connections {
        target: User
        function onUserChanged() { root.refreshFavorite() }
        function onUserLogged() { root.refreshFavorite() }
    }

    implicitWidth: 260
    implicitHeight: cardFrame.implicitHeight

    Rectangle {
        id: cardFrame
        anchors.fill: parent
        implicitHeight: cardCol.implicitHeight
        radius: 6
        color: NeroshopComponents.Style.surfaceColor
        border.color: root.cardFocused
            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
            : (root.cardHovered ? NeroshopComponents.Style.linkColor : NeroshopComponents.Style.borderColor)
        border.width: root.cardFocused ? 2 : 1
        clip: true

        MouseArea {
            id: cardMouse
            focus: true
            anchors.fill: parent
            enabled: root.listingKey.length > 0
            hoverEnabled: true
            activeFocusOnTab: true
            cursorShape: Qt.PointingHandCursor
            Accessible.role: Accessible.Button
            Accessible.name: root.productName
            Accessible.onPressAction: root.openProduct(root.item)
            Keys.onReturnPressed: if (!event.isAutoRepeat) root.openProduct(root.item)
            Keys.onEnterPressed: if (!event.isAutoRepeat) root.openProduct(root.item)
            Keys.onSpacePressed: if (!event.isAutoRepeat) root.openProduct(root.item)
            onClicked: root.openProduct(root.item)
        }

        ColumnLayout {
            id: cardCol
            anchors.fill: parent
            spacing: 0

            // Top product photo frame
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: root.compact ? 94 : 148
                Layout.margins: 1

                NeroshopComponents.ListingThumbnail {
                    anchors.fill: parent
                    anchors.margins: root.compact ? 5 : 7
                    listing: root.item
                    imagePadding: 0
                    compact: root.compact
                    emptyText: qsTr("No photo")
                    errorText: qsTr("Image unavailable")
                    radius: 5
                }

                Row {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.leftMargin: root.compact ? 11 : 13
                    anchors.topMargin: root.compact ? 11 : 13
                    spacing: 4

                    Rectangle {
                        visible: root.outOfStock
                        radius: 4
                        color: NeroshopComponents.Style.errorBgColor
                        border.color: NeroshopComponents.Style.errorColor
                        border.width: 1
                        implicitWidth: oosLabel.implicitWidth + 10
                        implicitHeight: oosLabel.implicitHeight + 4
                        Text {
                            id: oosLabel
                            anchors.centerIn: parent
                            text: qsTr("Out of stock")
                            textFormat: Text.PlainText
                            font.bold: true
                            font.pointSize: 8
                            color: NeroshopComponents.Style.errorTextColor
                        }
                    }

                    Rectangle {
                        visible: !root.outOfStock && root.conditionText.length > 0 && root.conditionText !== "New" && root.conditionText !== "Not applicable"
                        radius: 4
                        color: NeroshopComponents.Style.surfaceColor
                        border.color: NeroshopComponents.Style.borderColor
                        border.width: 1
                        implicitWidth: condLabel.implicitWidth + 10
                        implicitHeight: condLabel.implicitHeight + 4
                        TextMetrics {
                            id: conditionMetrics
                            font: condLabel.font
                            text: root.conditionText === "Refurbished/Renewed" ? qsTr("Refurbished") : root.conditionText
                            elide: Text.ElideRight
                            elideWidth: Math.max(0, cardFrame.width - 80)
                        }
                        Text {
                            id: condLabel
                            anchors.centerIn: parent
                            text: conditionMetrics.elidedText
                            textFormat: Text.PlainText
                            font.bold: true
                            font.pointSize: 7.5
                            color: NeroshopComponents.Style.mutedTextColor
                        }
                    }
                }

                // Top-right favorite toggle
                NeroshopComponents.ActionButton {
                    visible: User.logged && root.listingKey.length > 0
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.rightMargin: root.compact ? 10 : 13
                    anchors.topMargin: root.compact ? 10 : 13
                    variant: "icon"
                    implicitWidth: root.compact ? 26 : 28
                    implicitHeight: root.compact ? 26 : 28
                    iconText: FontAwesome.heart
                    iconSolid: root.favorited
                    iconColor: root.favorited ? NeroshopComponents.Style.errorColor : NeroshopComponents.Style.mutedTextColor
                    Accessible.name: root.favorited ? qsTr("Remove from favorites") : qsTr("Add to favorites")
                    onClicked: {
                        if (!User.logged) return
                        if (root.favorited) User.removeFromFavorites(root.listingKey)
                        else User.addToFavorites(root.listingKey)
                        root.refreshFavorite()
                    }
                }
            }

            // Card details body
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: root.compact ? 9 : 12
                Layout.rightMargin: root.compact ? 9 : 12
                Layout.topMargin: root.compact ? 2 : 4
                Layout.bottomMargin: root.compact ? 8 : 11
                spacing: root.compact ? 4 : 6

                // Product title (wrapped in fixed-height container so Qt always renders full 2 lines before eliding)
                Item {
                    Layout.fillWidth: true
                    visible: !root.hideDetails
                    Layout.preferredHeight: root.compact ? 34 : 38
                    clip: true

                    Text {
                        id: titleText
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        horizontalAlignment: root.centered ? Text.AlignHCenter : Text.AlignLeft
                        text: root.productName
                        textFormat: Text.PlainText
                        color: NeroshopComponents.Style.textColor
                        font.bold: true
                        font.pointSize: root.compact ? 9.5 : 10
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                }

                NeroshopComponents.PriceDisplay {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    clip: true
                    displayMode: root.priceMode
                    horizontalAlignment: root.centered ? Text.AlignHCenter : Text.AlignLeft
                    amount: ListingData.price(root.item, Backend)
                    currency: ListingData.text(root.item.currency, 12)
                    preferredFiat: root.preferredFiat
                    compact: true
                }

                Item { Layout.fillHeight: true }

                Rectangle {
                    Layout.fillWidth: true
                    visible: !root.hideDetails
                    height: 1
                    color: NeroshopComponents.Style.subtleBorderColor
                }

                // Seller + Rating footer
                ColumnLayout {
                    visible: !root.hideDetails
                    Layout.fillWidth: true
                    spacing: 3

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 5
                        Text {
                            text: FontAwesome.store
                            Accessible.ignored: true
                            font.family: FontAwesome.fontFamilySolid
                            font.weight: Font.Black
                            font.pixelSize: 10
                            color: NeroshopComponents.Style.mutedTextColor
                        }
                        Text {
                            Layout.fillWidth: true
                            text: root.sellerDisplay || qsTr("Unknown seller")
                            textFormat: Text.PlainText
                            font.pointSize: 8.5
                            color: NeroshopComponents.Style.mutedTextColor
                            elide: Text.ElideMiddle
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        NeroshopComponents.StarRating {
                            average: root.avgStars
                            count: root.ratingsCount
                            starSize: 10
                            showLabel: false
                        }
                        Text {
                            Layout.fillWidth: true
                            textFormat: Text.PlainText
                            font.pointSize: 8.5
                            color: NeroshopComponents.Style.mutedTextColor
                            elide: Text.ElideRight
                            text: root.ratingsCount <= 0
                                ? qsTr("No reviews yet")
                                : qsTr("%1 (%2)").arg(root.avgStars.toFixed(1)).arg(root.ratingsCount)
                        }
                    }
                }
            }
        }
    }
}
