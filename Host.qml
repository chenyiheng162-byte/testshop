import QtQuick 2.12
import QtQuick.Controls 2.12

Item {
    property bool open: false
    Loader {
        anchors.fill: parent
        active: parent.open
        sourceComponent: StackView { Component.onCompleted: push(Qt.createComponent(pageUrl), null, StackView.Immediate) }
    }
}
