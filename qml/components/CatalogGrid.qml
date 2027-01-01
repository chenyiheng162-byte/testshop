import QtQuick 2.12
import QtQuick.Controls 2.12
import "." as NeroshopComponents

GridView {
    id: catalogGrid
    property string preferredFiat: "USD"
    property int cardSpacing: 12
    property int minCardWidth: 256
    property bool hideDetails: false
    property int priceMode: 0
    readonly property int cardHeight: hideDetails ? 220 : 318
    readonly property int scrollReserve: ScrollBar.vertical.visible ? 12 : 0
    readonly property real usableWidth: Math.max(minCardWidth, width - scrollReserve)
    readonly property int columns: Math.max(1, Math.min(4, Math.floor((usableWidth + cardSpacing) / (minCardWidth + cardSpacing))))
    readonly property real cardWidth: Math.floor(usableWidth / columns) - cardSpacing

    signal openProductRequested(var item)
    cellWidth: Math.max(1, Math.floor(width / columns))
    cellHeight: cardHeight + cardSpacing
    // A page reset can invalidate delegates that Qt 5 is still incubating off screen.
    cacheBuffer: 0
    clip: true
    highlightMoveDuration: 0
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {
        policy: ScrollBar.AsNeeded
    }

    delegate: FocusScope {
        width: catalogGrid.cellWidth
        height: catalogGrid.cellHeight

        onActiveFocusChanged: if (activeFocus) catalogGrid.currentIndex = index

        NeroshopComponents.ListingCard {
            width: catalogGrid.cardWidth
            height: catalogGrid.cardHeight
            listing: modelData
            ratings: model.ratings
            hideDetails: catalogGrid.hideDetails
            priceMode: catalogGrid.priceMode
            centered: !!settingsDialog.gridDetailsAlignCenter
            focus: true
            preferredFiat: catalogGrid.preferredFiat
            compact: false
            onOpenProduct: function(item) {
                catalogGrid.openProductRequested(item)
            }
        }
    }
}
