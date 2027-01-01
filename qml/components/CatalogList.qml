import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
import FontAwesome 1.0
import "." as NeroshopComponents
import "ListingData.js" as ListingData

ListView {
    id: catalogList
    property string preferredFiat: "USD"
    property bool hideDetails: false
    property int priceMode: 0
    spacing: 10
    clip: true
    highlightMoveDuration: 0
    boundsBehavior: Flickable.StopAtBounds
    signal openProductRequested(var item)

    ScrollBar.vertical: ScrollBar {
        policy: ScrollBar.AsNeeded
    }

    delegate: FocusScope {
        id: rowScope
        width: catalogList.width - (catalogList.ScrollBar.vertical.visible ? 12 : 2)
        height: rowCard.implicitHeight

        onActiveFocusChanged: if (activeFocus) catalogList.currentIndex = index
        readonly property var item: modelData || ({})
        readonly property var itemRatings: model.ratings || []
        readonly property string listingKey: String(item.key || "")
        readonly property string productName: ListingData.text(item.product_name, 160) || qsTr("Untitled listing")
        readonly property string productDesc: ListingData.text(item.product_description, 256)
        readonly property string sellerDisplay: ListingData.seller(item, Backend) || qsTr("Unknown seller")
        readonly property bool outOfStock: item.quantity === 0
        readonly property string conditionText: ListingData.text(item.condition, 32)
        readonly property string categoryText: ListingData.text(item.product_categories && item.product_categories[0], 80)
        readonly property string locationText: ListingData.text(item.location, 64)
        readonly property real avgStars: Backend.getProductAverageStars(itemRatings)
        readonly property int ratingsCount: Backend.getProductStarCount(itemRatings)
        readonly property bool narrowRow: width < 660

        property bool favorited: false
        function refreshFavorite() {
            favorited = Boolean(User.logged && listingKey.length > 0 && User.hasFavorited(listingKey))
        }
        onListingKeyChanged: refreshFavorite()
        Component.onCompleted: refreshFavorite()
        Connections {
            target: User
            function onUserChanged() { rowScope.refreshFavorite() }
            function onUserLogged() { rowScope.refreshFavorite() }
        }

        Rectangle {
            id: rowCard
            anchors.left: parent.left
            anchors.right: parent.right
            implicitHeight: Math.max(142, contentRow.implicitHeight + 24)
            radius: 6
            color: NeroshopComponents.Style.surfaceColor
            border.color: rowMouse.activeFocus
                ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                : (rowMouse.containsMouse ? NeroshopComponents.Style.linkColor : NeroshopComponents.Style.borderColor)
            border.width: rowMouse.activeFocus ? 2 : 1
            clip: true

            MouseArea {
                id: rowMouse
                focus: true
                enabled: rowScope.listingKey.length > 0
                anchors.fill: parent
                hoverEnabled: true
                activeFocusOnTab: true
                cursorShape: Qt.PointingHandCursor
                Accessible.role: Accessible.Button
                Accessible.name: rowScope.productName
                Accessible.onPressAction: catalogList.openProductRequested(rowScope.item)
                Keys.onReturnPressed: if (!event.isAutoRepeat) catalogList.openProductRequested(rowScope.item)
                Keys.onEnterPressed: if (!event.isAutoRepeat) catalogList.openProductRequested(rowScope.item)
                Keys.onSpacePressed: if (!event.isAutoRepeat) catalogList.openProductRequested(rowScope.item)
                onClicked: catalogList.openProductRequested(rowScope.item)
            }

            RowLayout {
                id: contentRow
                anchors.fill: parent
                anchors.margins: 12
                spacing: 14

                // Left thumbnail
                Item {
                    Layout.preferredWidth: rowScope.narrowRow ? 112 : 148
                    Layout.preferredHeight: rowScope.narrowRow ? 104 : 118
                    Layout.alignment: Qt.AlignTop

                    NeroshopComponents.ListingThumbnail {
                        anchors.fill: parent
                        listing: rowScope.item
                        imagePadding: 0
                        compact: rowScope.narrowRow
                        emptyText: qsTr("No photo")
                        errorText: qsTr("Image unavailable")
                        radius: 5
                    }

                }

                // Middle product info column
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumWidth: 0
                    spacing: 5

                    Text {
                        Layout.fillWidth: true
                        text: rowScope.productName
                        textFormat: Text.PlainText
                        color: NeroshopComponents.Style.textColor
                        font.bold: true
                        font.pointSize: 11
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }

                    Text {
                        visible: !catalogList.hideDetails && rowScope.productDesc.length > 0
                        Layout.fillWidth: true
                        text: rowScope.productDesc
                        textFormat: Text.PlainText
                        color: NeroshopComponents.Style.mutedTextColor
                        font.pointSize: 9
                        elide: Text.ElideRight
                        maximumLineCount: 1
                    }

                    // Metadata badges (condition, category, location)
                    Flow {
                        visible: !catalogList.hideDetails
                        Layout.fillWidth: true
                        spacing: 6

                        Rectangle {
                            visible: rowScope.conditionText.length > 0 && rowScope.conditionText !== "Not applicable"
                            radius: 4
                            color: NeroshopComponents.Style.surfaceAltColor
                            border.color: NeroshopComponents.Style.subtleBorderColor
                            implicitWidth: Math.min(200, listCondLabel.implicitWidth + 12)
                            implicitHeight: listCondLabel.implicitHeight + 4
                            Text {
                                id: listCondLabel
                                width: parent.width - 12
                                elide: Text.ElideRight
                                anchors.centerIn: parent
                                text: rowScope.conditionText === "Refurbished/Renewed" ? qsTr("Refurbished") : rowScope.conditionText
                                textFormat: Text.PlainText
                                font.pointSize: 8
                                font.bold: true
                                color: NeroshopComponents.Style.textColor
                            }
                        }

                        Rectangle {
                            visible: rowScope.categoryText.length > 0
                            radius: 4
                            color: NeroshopComponents.Style.surfaceAltColor
                            border.color: NeroshopComponents.Style.subtleBorderColor
                            implicitWidth: Math.min(200, listCatLabel.implicitWidth + 12)
                            implicitHeight: listCatLabel.implicitHeight + 4
                            Text {
                                id: listCatLabel
                                width: parent.width - 12
                                elide: Text.ElideRight
                                anchors.centerIn: parent
                                text: rowScope.categoryText
                                textFormat: Text.PlainText
                                font.pointSize: 8
                                color: NeroshopComponents.Style.mutedTextColor
                            }
                        }

                        Row {
                            visible: rowScope.locationText.length > 0
                            spacing: 4
                            height: 18
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: FontAwesome.locationDot
                                Accessible.ignored: true
                                font.family: FontAwesome.fontFamilySolid
                                font.weight: Font.Black
                                font.pixelSize: 10
                                color: NeroshopComponents.Style.mutedTextColor
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                width: implicitWidth > 180 ? 180 : undefined
                                elide: Text.ElideRight
                                text: rowScope.locationText
                                textFormat: Text.PlainText
                                font.pointSize: 8.5
                                color: NeroshopComponents.Style.mutedTextColor
                            }
                        }
                    }

                    Item { Layout.fillHeight: true }

                    // Seller & Rating row
                    RowLayout {
                        visible: !catalogList.hideDetails
                        Layout.fillWidth: true
                        spacing: 12

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 5
                            Text {
                                text: FontAwesome.store
                                Accessible.ignored: true
                                font.family: FontAwesome.fontFamilySolid
                                font.weight: Font.Black
                                font.pixelSize: 11
                                color: NeroshopComponents.Style.mutedTextColor
                            }
                            Text {
                                Layout.fillWidth: true
                                text: rowScope.sellerDisplay
                                textFormat: Text.PlainText
                                font.pointSize: 9
                                color: NeroshopComponents.Style.linkColor
                                elide: Text.ElideMiddle
                            }
                        }

                        NeroshopComponents.StarRating {
                            average: rowScope.avgStars
                            count: rowScope.ratingsCount
                            starSize: 11
                            showLabel: true
                        }
                    }
                }

                // Vertical hairline separator
                Rectangle {
                    visible: !rowScope.narrowRow
                    Layout.fillHeight: true
                    Layout.preferredWidth: 1
                    color: NeroshopComponents.Style.subtleBorderColor
                }

                // Right pricing & actions column
                ColumnLayout {
                    Layout.preferredWidth: rowScope.narrowRow ? 148 : 186
                    Layout.fillHeight: true
                    spacing: 6

                    NeroshopComponents.PriceDisplay {
                        Layout.fillWidth: true
                        amount: ListingData.price(rowScope.item, Backend)
                        displayMode: catalogList.priceMode
                        clip: true
                        currency: ListingData.text(rowScope.item.currency, 12)
                        preferredFiat: catalogList.preferredFiat
                        compact: false
                        horizontalAlignment: Text.AlignRight
                        showUnavailableNote: true
                    }

                    Row {
                        visible: rowScope.item.quantity !== undefined
                        Layout.alignment: Qt.AlignRight
                        spacing: 5
                        Rectangle {
                            width: 7
                            height: 7
                            radius: 3.5
                            anchors.verticalCenter: parent.verticalCenter
                            color: rowScope.outOfStock ? NeroshopComponents.Style.errorColor : NeroshopComponents.Style.successColor
                        }
                        Text {
                            textFormat: Text.PlainText
                            font.pointSize: 8.5
                            font.bold: true
                            color: rowScope.outOfStock ? NeroshopComponents.Style.errorColor : NeroshopComponents.Style.successColor
                            text: rowScope.outOfStock
                                ? qsTr("Out of stock")
                                : (rowScope.item.quantity !== undefined ? qsTr("%1 in stock").arg(rowScope.item.quantity) : "")
                        }
                    }

                    Item { Layout.fillHeight: true }

                    RowLayout {
                        Layout.alignment: Qt.AlignRight
                        spacing: 6

                        NeroshopComponents.ActionButton {
                            visible: User.logged && rowScope.listingKey.length > 0
                            variant: "icon"
                            compact: true
                            implicitWidth: 30
                            implicitHeight: 28
                            iconText: FontAwesome.heart
                            iconSolid: rowScope.favorited
                            iconColor: rowScope.favorited ? NeroshopComponents.Style.errorColor : NeroshopComponents.Style.mutedTextColor
                            Accessible.name: rowScope.favorited ? qsTr("Remove from favorites") : qsTr("Add to favorites")
                            onClicked: {
                                if (!User.logged) return
                                if (rowScope.favorited) User.removeFromFavorites(rowScope.listingKey)
                                else User.addToFavorites(rowScope.listingKey)
                                rowScope.refreshFavorite()
                            }
                        }

                        NeroshopComponents.ActionButton {
                            enabled: rowScope.listingKey.length > 0
                            variant: "secondary"
                            compact: true
                            implicitHeight: 28
                            text: qsTr("View item")
                            Accessible.name: qsTr("View %1").arg(rowScope.productName)
                            onClicked: catalogList.openProductRequested(rowScope.item)
                        }
                    }
                }
            }
        }
    }
}
