import QtQuick 2.12

ListingImage {
    id: photo
    property Item tile
    property Flickable viewport
    property bool automatic: true

    // GridView keeps delegates outside the clip. Home also nests its Flow
    // inside layouts. Read each position so relayouts invalidate the binding.
    function nearViewport(item, flick) {
        if (!item || !flick || flick.width <= 0 || flick.height <= 0) return false
        let x = -flick.contentX
        let y = -flick.contentY
        for (let p = item; p !== flick.contentItem; p = p.parent) {
            if (!p) return false
            x += p.x
            y += p.y
        }
        return x < flick.width && x + item.width > 0
                && y < flick.height + 32 && y + item.height > -32
    }

    readonly property bool inRange: visible && nearViewport(tile, viewport)
    property bool settled: false
    property bool retriedOnConnect: false
    onInRangeChanged: if (!inRange) {
        settled = false
        retriedOnConnect = false
    }

    // The daemon or Tor may be ready only after the bounded retries finish.
    readonly property bool daemonReady: typeof Backend !== "undefined" && !!Backend && Backend.imageNetworkReady
    onDaemonReadyChanged: {
        if (daemonReady && automatic && inRange && !retriedOnConnect && status === Image.Error) {
            retriedOnConnect = true
            settled = false
            settle.restart()
        }
    }
    Timer {
        id: settle
        interval: 150
        running: photo.inRange
        onTriggered: photo.settled = true
    }

    function cardSource(item, automatic) {
        if (!item || !item.key) return ""
        if (item.thumbnail_image !== undefined) {
            const thumb = item.thumbnail_image
            if (!thumb || typeof thumb.manifest !== "string" || !thumb.manifest.startsWith("thumb:")) return ""
            return imageSource({key: item.key, product_images: [thumb]}, 0, automatic ? "card" : "local")
        }
        if (!item.product_images || !item.product_images.length)
            return "image://listing?id=" + encodeURIComponent(item.key) + "&image_id=thumbnail.jpg"
        return imageSource(item, 0, automatic ? "card" : "local")
    }

    // Clearing the source releases this viewer, including during a flick.
    source: inRange && settled ? cardSource(listing, automatic) : ""
    sourceSize: Qt.size(200, 200)
    retryLimit: 0
}
