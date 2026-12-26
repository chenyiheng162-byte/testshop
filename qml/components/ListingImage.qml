import QtQuick 2.12

Image {
    id: view
    property var listing
    property int imageIndex: 0
    readonly property var record: listing && listing.product_images &&
                                  imageIndex >= 0 && imageIndex < listing.product_images.length
                                  ? listing.product_images[imageIndex] : null
    source: record && record.name && listing.key
            ? "image://listing/" + encodeURIComponent(listing.key) + "/" +
              encodeURIComponent(record.name) + (imageIndex === 0 ? "/cover" : "")
            : ""
    asynchronous: true
    cache: false // The provider caches verified images. Let a later visit retry a miss.
    fillMode: Image.PreserveAspectFit
    mipmap: true

    Rectangle {
        visible: view.status !== Image.Ready
        anchors.fill: parent
        color: "#808080" // the icon is white, and so are many of the tiles behind it
        Image {
            anchors.fill: parent
            anchors.margins: parent.width / 8
            fillMode: Image.PreserveAspectFit
            source: "qrc:/assets/images/image_gallery.png"
        }
    }
}
