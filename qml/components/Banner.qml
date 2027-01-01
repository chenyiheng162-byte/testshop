import QtQuick 2.12
import QtQuick.Controls 2.12
import FontAwesome 1.0
import "." as NeroshopComponents

FocusScope {
    id: banner
    implicitWidth: 600
    implicitHeight: 164

    property int rotationInterval: 6000
    property alias currentIndex: view.currentIndex
    property alias count: view.count
    default property alias content: view.contentData

    function step(delta) {
        if (view.count <= 1) return
        view.currentIndex = (view.currentIndex + delta + view.count) % view.count
        if (rotationTimer.running) rotationTimer.restart()
    }

    activeFocusOnTab: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Featured banners, slide %1 of %2. Use left and right arrow keys to switch.")
        .arg(view.currentIndex + 1).arg(Math.max(1, view.count))
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)

    Rectangle {
        id: frame
        anchors.fill: parent
        radius: 6
        color: "#2b2340"
        border.color: banner.activeFocus
            ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
            : NeroshopComponents.Style.borderColor
        border.width: banner.activeFocus ? 2 : 1
        clip: true

        SwipeView {
            id: view
            anchors.fill: parent
            anchors.margins: frame.border.width
            clip: true
            interactive: true
            orientation: Qt.Horizontal
            currentIndex: 0
        }

        NeroshopComponents.ActionButton {
            visible: view.count > 1
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            variant: "icon"
            implicitWidth: 32
            implicitHeight: 32
            iconText: FontAwesome.angleLeft
            Accessible.name: qsTr("Previous banner")
            onClicked: banner.step(-1)
        }

        NeroshopComponents.ActionButton {
            visible: view.count > 1
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            variant: "icon"
            implicitWidth: 32
            implicitHeight: 32
            iconText: FontAwesome.angleRight
            Accessible.name: qsTr("Next banner")
            onClicked: banner.step(1)
        }

        // Pill pagination indicator at bottom center
        Rectangle {
            visible: view.count > 1
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 10
            anchors.horizontalCenter: parent.horizontalCenter
            radius: height / 2
            color: "#66141419"
            implicitWidth: indicator.implicitWidth + 14
            implicitHeight: 18

            PageIndicator {
                id: indicator
                anchors.centerIn: parent
                interactive: true
                count: view.count
                currentIndex: view.currentIndex
                padding: 0
                spacing: 6
                onCurrentIndexChanged: if (view.currentIndex !== currentIndex) view.currentIndex = currentIndex
                delegate: Rectangle {
                    implicitWidth: index === indicator.currentIndex ? 18 : 7
                    implicitHeight: 7
                    radius: 3.5
                    color: "#ffffff"
                    opacity: index === indicator.currentIndex ? 0.95 : 0.45
                }
            }
        }
    }

    Timer {
        id: rotationTimer
        interval: Math.max(1000, banner.rotationInterval)
        repeat: true
        running: banner.rotationInterval > 0 && view.count > 1 && !banner.activeFocus
        onTriggered: banner.step(1)
    }
}
