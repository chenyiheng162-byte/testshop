import QtQuick 2.12
import QtQuick.Controls 2.12
import FontAwesome 1.0
import "." as NeroshopComponents

Row {
    id: paginationBar
    spacing: 8
    property alias firstButton: backButton
    property alias secondButton: forwardButton
    property alias numberField: currentPageTextField
    property int currentIndex: 0
    property int count: 0
    readonly property int pageNumber: count > 0 ? currentIndex + 1 : 0
    signal pageRequested(int page)

    function submitNumber(text) {
        if (count > 0 && /^[0-9]+$/.test(text))
            pageRequested(Math.max(1, Math.min(count, Number(text))))
        currentPageTextField.text = String(pageNumber)
    }
    onPageNumberChanged: currentPageTextField.text = String(pageNumber)
    Component.onCompleted: currentPageTextField.text = String(pageNumber)

    property real buttonWidth: 94
    property real buttonRadius: 5
    property bool showDirectionalIcons: true
    width: childrenRect.width
    height: childrenRect.height

    NeroshopComponents.ActionButton {
        id: backButton
        variant: "secondary"
        compact: true
        implicitWidth: paginationBar.buttonWidth
        implicitHeight: 34
        iconText: paginationBar.showDirectionalIcons ? FontAwesome.angleLeft : ""
        text: qsTr("Previous")
        Accessible.name: qsTr("Previous page")
        enabled: paginationBar.pageNumber > 1
        activeFocusOnTab: true
        onClicked: paginationBar.pageRequested(paginationBar.pageNumber - 1)
    }

    Row {
        anchors.verticalCenter: backButton.verticalCenter
        spacing: 6

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Page")
            textFormat: Text.PlainText
            font.pointSize: 9.5
            color: NeroshopComponents.Style.mutedTextColor
        }

        TextField {
            id: currentPageTextField
            width: 46
            height: 32
            enabled: paginationBar.count > 0
            activeFocusOnTab: true
            Accessible.name: qsTr("Page number")
            text: String(paginationBar.pageNumber)
            horizontalAlignment: TextInput.AlignHCenter
            verticalAlignment: TextInput.AlignVCenter
            inputMethodHints: Qt.ImhDigitsOnly
            font.pointSize: 9.5
            font.bold: true
            selectByMouse: true
            color: NeroshopComponents.Style.textColor
            onEditingFinished: paginationBar.submitNumber(text)
            background: Rectangle {
                radius: paginationBar.buttonRadius
                color: NeroshopComponents.Style.surfaceColor
                border.width: currentPageTextField.activeFocus ? 2 : 1
                border.color: currentPageTextField.activeFocus
                    ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                    : NeroshopComponents.Style.borderColor
            }
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("of %1").arg(Math.max(1, paginationBar.count))
            textFormat: Text.PlainText
            font.pointSize: 9.5
            color: NeroshopComponents.Style.mutedTextColor
        }
    }

    Button {
        id: forwardButton
        implicitWidth: paginationBar.buttonWidth
        implicitHeight: 34
        enabled: paginationBar.pageNumber < paginationBar.count
        activeFocusOnTab: true
        hoverEnabled: true
        Accessible.name: qsTr("Next page")
        onClicked: paginationBar.pageRequested(paginationBar.pageNumber + 1)
        Keys.onReturnPressed: if (!event.isAutoRepeat && enabled) clicked()
        Keys.onEnterPressed: if (!event.isAutoRepeat && enabled) clicked()
        Keys.onSpacePressed: if (!event.isAutoRepeat && enabled) clicked()
        background: Rectangle {
            radius: paginationBar.buttonRadius
            color: !forwardButton.enabled ? NeroshopComponents.Style.surfaceAltColor
                : (forwardButton.hovered ? NeroshopComponents.Style.surfaceAltColor : NeroshopComponents.Style.surfaceColor)
            border.color: forwardButton.activeFocus
                ? (NeroshopComponents.Style.darkTheme ? "#b5a5ff" : NeroshopComponents.Style.neroshopPurpleColor)
                : NeroshopComponents.Style.borderColor
            border.width: forwardButton.activeFocus ? 2 : 1
        }
        contentItem: Item {
            Row {
                anchors.centerIn: parent
                spacing: 6
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: qsTr("Next")
                    textFormat: Text.PlainText
                    font.pointSize: 10
                    color: forwardButton.enabled ? NeroshopComponents.Style.textColor : NeroshopComponents.Style.mutedTextColor
                }
                Text {
                    visible: paginationBar.showDirectionalIcons
                    anchors.verticalCenter: parent.verticalCenter
                    text: FontAwesome.angleRight
                    Accessible.ignored: true
                    font.family: FontAwesome.fontFamilySolid
                    font.weight: Font.Black
                    font.pixelSize: 13
                    color: forwardButton.enabled ? NeroshopComponents.Style.textColor : NeroshopComponents.Style.mutedTextColor
                }
            }
        }
        MouseArea {
            anchors.fill: parent
            onPressed: mouse.accepted = false
            cursorShape: forwardButton.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        }
    }
}
