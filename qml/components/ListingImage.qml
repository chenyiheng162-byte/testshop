import QtQuick 2.12

Image {
    id: view
    property var listing
    property int imageIndex: 0

    function imageSource(item, index) {
        const images = item && item.product_images
        const record = images && index >= 0 && index < images.length && images[index]
        if (!record || !record.name || !item.key) return ""
        return "image://listing/" + encodeURIComponent(item.key) + "/" + encodeURIComponent(record.name)
                + (record.manifest ? "/" + record.manifest : "") + (index === 0 ? "/cover" : "")
    }

    source: imageSource(listing, imageIndex)
    asynchronous: true
    cache: false // Let a later visit retry a miss. The provider caches verified images.
    fillMode: Image.PreserveAspectFit
    mipmap: true

    Image {
        visible: view.status !== Image.Ready
        anchors.fill: parent
        fillMode: Image.PreserveAspectFit
        source: "qrc:/assets/images/image_gallery.png"
    }
}
