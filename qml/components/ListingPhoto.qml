import QtQuick 2.12
import "." as NeroshopComponents
import "ListingImage.js" as ListingImage

Image {
    id: productImage
    property var listing
    fillMode: Image.PreserveAspectFit
    mipmap: true
    asynchronous: true

    onListingChanged: {
        // Retry even when a refreshed listing still has the same filename.
        source = ""
        source = ListingImage.source(listing)
    }
    onStatusChanged: {
        if (status === Image.Error && listing && listing.key) {
            const thumbnail = ListingImage.source({key: listing.key})
            if (source.toString() !== thumbnail) source = thumbnail
        }
    }

    Rectangle {
        visible: productImage.status === Image.Error
        anchors.centerIn: parent
        width: Math.min(64, parent.width, parent.height)
        height: width
        radius: 3
        color: NeroshopComponents.Style.moneroGrayColor
        Image {
            anchors.fill: parent
            anchors.margins: parent.width / 8
            source: "qrc:/assets/images/image_gallery.png"
            mipmap: true
        }
    }
}
