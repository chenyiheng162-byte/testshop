import QtQuick 2.12
import "." as NeroshopComponents

Image {
    id: view
    property var listing
    property int imageIndex: 0
    property bool retrying: false
    onSourceChanged: retrying = false

    function imageSource(item, index) {
        const images = item && item.product_images
        const record = images && index >= 0 && index < images.length && images[index]
        if (!record || !record.name || !item.key) return ""
        return "image://listing/" + encodeURIComponent(item.key) + "/" + encodeURIComponent(record.name)
                + (record.manifest ? "/" + record.manifest : "") + (index === 0 ? "/cover" : "")
    }

    source: imageSource(listing, imageIndex)

    // A first request often fails while Tor is still opening the circuit, so ask again by itself
    property int retryLimit: 3
    property int retries: 0
    onListingChanged: { retry.stop(); retries = 0 }
    onImageIndexChanged: { retry.stop(); retries = 0 }
    onStatusChanged: if (status === Image.Error && retries < retryLimit) retry.restart()
    function reload(manual) {
        if (status !== Image.Error) return
        retry.stop()
        retries = manual ? 0 : retries + 1
        source = ""
        source = Qt.binding(function() { return view.imageSource(view.listing, view.imageIndex) })
        retrying = true
    }
    Timer {
        id: retry
        // Separate slots for the six gallery items, even when they fail together.
        interval: [2000, 5000, 11000][Math.min(view.retries, 2)] + view.imageIndex * 250 + Math.floor(Math.random() * 200)
        onTriggered: view.reload(false)
    }
    MouseArea {
        anchors.fill: parent
        enabled: view.retryLimit > 0 && view.status === Image.Error
        cursorShape: Qt.PointingHandCursor
        onClicked: view.reload(true)
    }
    asynchronous: true
    cache: false // Let a later visit retry a miss. The provider caches verified images.
    fillMode: Image.PreserveAspectFit
    mipmap: true

    Image {
        visible: view.status !== Image.Ready
        anchors.fill: parent
        fillMode: Image.PreserveAspectFit
        source: "qrc:/assets/images/image_gallery.png"

        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            visible: view.retryLimit > 0 && (view.status === Image.Loading || view.status === Image.Error)
            width: Math.min(view.width, message.implicitWidth + 12)
            readonly property bool compact: view.width <= 100
            height: message.height + (compact ? 4 : 8)
            radius: 4
            color: NeroshopComponents.Style.surfaceAltColor
            Text {
                id: message
                anchors.centerIn: parent
                width: Math.max(0, parent.width - 12)
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                color: NeroshopComponents.Style.textColor
                text: {
                    if (view.status === Image.Loading)
                        return view.retrying ? qsTr("Retrying…") : qsTr("Loading…")
                    if (view.retries < view.retryLimit)
                        return parent.compact ? qsTr("Retrying…") : qsTr("Retrying soon…")
                    return parent.compact ? qsTr("Retry") : qsTr("Failed. Click to retry")
                }
            }
        }
    }
}
