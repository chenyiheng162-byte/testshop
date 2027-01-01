import QtQuick 2.12
import QtQuick.Controls 2.12
import "." as NeroshopComponents

Rectangle {
    id: viewToggle
    radius: 5
    readonly property int currentIndex: settingsDialog.catalogViewBox.currentIndex === 1 ? 1 : 0

    function selectView(idx) {
        settingsDialog.catalogViewBox.currentIndex = idx
    }

    implicitWidth: row.implicitWidth + 6
    implicitHeight: 34
    width: implicitWidth
    height: implicitHeight
    color: NeroshopComponents.Style.surfaceColor
    border.color: NeroshopComponents.Style.borderColor
    border.width: 1

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        Button {
            id: gridBtn
            checked: viewToggle.currentIndex === 0
            text: qsTr("Grid view")
            Accessible.role: Accessible.Button
            Accessible.name: qsTr("Grid view")
            activeFocusOnTab: true
            hoverEnabled: true
            implicitWidth: 32
            implicitHeight: 28
            padding: 0
            onClicked: viewToggle.selectView(0)
            Keys.onReturnPressed: if (!event.isAutoRepeat) clicked()
            Keys.onEnterPressed: if (!event.isAutoRepeat) clicked()
            Keys.onSpacePressed: if (!event.isAutoRepeat) clicked()
            ToolTip.visible: hovered
            ToolTip.text: qsTr("Grid view")
            ToolTip.delay: 400

            background: Rectangle {
                radius: 4
                color: gridBtn.checked ? NeroshopComponents.Style.neroshopPurpleColor
                    : (gridBtn.hovered ? NeroshopComponents.Style.surfaceAltColor : "transparent")
                border.color: gridBtn.activeFocus
                    ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                    : "transparent"
                border.width: gridBtn.activeFocus ? 2 : 0
            }
            contentItem: Item {
                Grid {
                    anchors.centerIn: parent
                    columns: 2
                    spacing: 2
                    Repeater {
                        model: 4
                        Rectangle {
                            width: 5
                            height: 5
                            radius: 1
                            color: gridBtn.checked ? "#ffffff" : NeroshopComponents.Style.mutedTextColor
                        }
                    }
                }
            }
            MouseArea {
                anchors.fill: parent
                onPressed: mouse.accepted = false
                cursorShape: !gridBtn.checked ? Qt.PointingHandCursor : Qt.ArrowCursor
            }
        }

        Button {
            id: listBtn
            checked: viewToggle.currentIndex === 1
            text: qsTr("List view")
            Accessible.role: Accessible.Button
            Accessible.name: qsTr("List view")
            activeFocusOnTab: true
            hoverEnabled: true
            implicitWidth: 32
            implicitHeight: 28
            padding: 0
            onClicked: viewToggle.selectView(1)
            Keys.onReturnPressed: if (!event.isAutoRepeat) clicked()
            Keys.onEnterPressed: if (!event.isAutoRepeat) clicked()
            Keys.onSpacePressed: if (!event.isAutoRepeat) clicked()
            ToolTip.visible: hovered
            ToolTip.text: qsTr("List view")
            ToolTip.delay: 400

            background: Rectangle {
                radius: 4
                color: listBtn.checked ? NeroshopComponents.Style.neroshopPurpleColor
                    : (listBtn.hovered ? NeroshopComponents.Style.surfaceAltColor : "transparent")
                border.color: listBtn.activeFocus
                    ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                    : "transparent"
                border.width: listBtn.activeFocus ? 2 : 0
            }
            contentItem: Item {
                Column {
                    anchors.centerIn: parent
                    spacing: 3
                    Repeater {
                        model: 3
                        Row {
                            spacing: 2
                            Rectangle {
                                width: 3
                                height: 2
                                radius: 1
                                color: listBtn.checked ? "#ffffff" : NeroshopComponents.Style.mutedTextColor
                            }
                            Rectangle {
                                width: 9
                                height: 2
                                radius: 1
                                color: listBtn.checked ? "#ffffff" : NeroshopComponents.Style.mutedTextColor
                            }
                        }
                    }
                }
            }
            MouseArea {
                anchors.fill: parent
                onPressed: mouse.accepted = false
                cursorShape: !listBtn.checked ? Qt.PointingHandCursor : Qt.ArrowCursor
            }
        }
    }
}
