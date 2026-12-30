import QtQuick 2.12
import FontAwesome 1.0
import "." as NeroshopComponents

Rectangle {
    id: root
    property string listingKey: ""
    property string imageName: ""
    // A product_images entry. Its name and manifest change together, so it is one property.
    property var record: null
    property bool fallbackToThumbnail: true
    property string emptyText: qsTr("No photo")
    property string errorText: qsTr("Image unavailable")
    property int imagePadding: 6
    property bool compact: false
    property bool primaryFailed: false
    property bool fallbackFailed: false

    readonly property string photoName: String((record && record.name) || imageName)
    readonly property string manifest: String((record && record.manifest) || "")
    // With piece hashes the provider can fetch the photo from the seller.
    // The query form only reads files that are already on this computer.
    readonly property string primarySource: !(listingKey && photoName) ? ""
        : manifest ? "image://listing/%1/%2/%3".arg(encodeURIComponent(listingKey)).arg(encodeURIComponent(photoName)).arg(manifest)
        : "image://listing?id=%1&image_id=%2".arg(listingKey).arg(photoName)
    property int retries: 0
    readonly property string resolvedSource: (primarySource && !primaryFailed) ? primarySource
        // Not while primarySource is still catching up with a new key or name
        : (listingKey && fallbackToThumbnail && (primaryFailed || !((record && record.name) || imageName)) && photoName !== "thumbnail.jpg" && !fallbackFailed
            ? "image://listing?id=%1&image_id=thumbnail.jpg".arg(listingKey) : "")
    // Where a missing photo is normal, errorText equals emptyText and no warning is shown.
    readonly property bool isBroken: !resolvedSource && (primaryFailed || fallbackFailed) && errorText !== emptyText
    readonly property bool isLoading: resolvedSource.length > 0 && img.status === Image.Loading
    onPrimarySourceChanged: {
        retry.stop()
        retries = 0
        primaryFailed = false
        fallbackFailed = false
    }

    // A first request often fails while Tor is still opening the circuit, so ask again by itself
    function reload(manual) {
        if (!primaryFailed) return
        retry.stop()
        retries = manual ? 0 : retries + 1
        fallbackFailed = false
        primaryFailed = false
    }
    Timer {
        id: retry
        interval: [12000, 30000, 60000][Math.min(root.retries, 2)] + Math.floor(Math.random() * 3000)
        onTriggered: root.reload(false)
    }

    color: NeroshopComponents.Style.surfaceAltColor
    border.color: NeroshopComponents.Style.subtleBorderColor
    radius: 5
    clip: true

    Image {
        id: img
        anchors.fill: parent
        anchors.margins: root.imagePadding
        source: root.resolvedSource
        fillMode: Image.PreserveAspectFit
        mipmap: true
        asynchronous: true
        cache: !root.manifest // Let a later visit retry a miss. The provider caches verified images.
        visible: status === Image.Ready
        onStatusChanged: {
            if (status === Image.Error && root.resolvedSource) {
                if (root.primarySource && !root.primaryFailed) {
                    root.primaryFailed = true
                    if (root.manifest && root.retries < 3) retry.restart()
                } else root.fallbackFailed = true
            }
        }
    }
    Column {
        anchors.centerIn: parent
        width: Math.max(0, parent.width - (root.compact ? 6 : 16))
        spacing: root.compact ? 3 : 8
        visible: !(root.resolvedSource && img.status === Image.Ready)
        Rectangle {
            visible: !root.isLoading && !root.isBroken
            anchors.horizontalCenter: parent.horizontalCenter
            width: root.compact ? 20 : 40
            height: root.compact ? 15 : 30
            radius: 3
            color: "transparent"
            border.color: NeroshopComponents.Style.mutedTextColor
            border.width: root.compact ? 1.5 : 2
            opacity: 0.7
            Rectangle {
                width: root.compact ? 3 : 6
                height: width
                radius: width / 2
                x: root.compact ? 4 : 7
                y: root.compact ? 3 : 6
                color: NeroshopComponents.Style.mutedTextColor
            }
        }
        Text {
            visible: root.isLoading || root.isBroken
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.isLoading ? FontAwesome.clock : FontAwesome.triangleExclamation
            Accessible.ignored: true
            font.family: FontAwesome.fontFamilySolid
            font.weight: Font.Black
            font.pixelSize: root.compact ? 15 : 26
            color: root.isBroken ? NeroshopComponents.Style.warningColor : NeroshopComponents.Style.mutedTextColor
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: root.compact ? Text.NoWrap : Text.WordWrap
            elide: Text.ElideRight
            textFormat: Text.PlainText
            text: root.isLoading ? qsTr("Loading...") : (root.isBroken ? root.errorText : root.emptyText)
            font.pointSize: root.compact ? 7 : 10
            color: NeroshopComponents.Style.mutedTextColor
        }
    }
}
