import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12

Page {
	id: cartPage
	background: Rectangle {
        color: "transparent"
    }

    function removeUnits(key, units) {
        if (!User.removeFromCart(key, units)) {
            messageBox.text = qsTr("Could not update your cart. Sign in again to reload saved quantities.")
            messageBox.open()
        }
    }

    Label {
        text: User.logged ? qsTr("Your cart is empty.") : qsTr("Sign in to view your cart.")
        visible: cartList.count === 0
        anchors.centerIn: parent
    }
    ListView {
        id: cartList
        anchors.fill: parent
        anchors.margins: 16
        clip: true
        model: User.logged ? User.cartItems : []
        ScrollBar.vertical: ScrollBar {}
        delegate: RowLayout {
            width: cartList.width - 16
            height: 64
            spacing: 12
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Label {
                    Layout.fillWidth: true
                    text: modelData.name || qsTr("Listing name unavailable")
                    textFormat: Text.PlainText
                    font.bold: true
                    elide: Text.ElideRight
                }
                Label {
                    Layout.fillWidth: true
                    text: modelData.key
                    textFormat: Text.PlainText
                    elide: Text.ElideMiddle
                    opacity: 0.75
                }
            }
            Label { text: qsTr("Qty. %1").arg(modelData.quantity) }
            Button {
                text: qsTr("−1")
                enabled: !User.ordering && modelData.quantity > 1
                onClicked: cartPage.removeUnits(modelData.key, 1)
            }
            Button {
                text: qsTr("Remove")
                enabled: !User.ordering
                onClicked: cartPage.removeUnits(modelData.key, modelData.quantity)
            }
        }
    }
    footer: Button {
        text: qsTr("Checkout")
        enabled: User.logged && !User.ordering && cartList.count > 0
        onClicked: pageStack.pushPage("qrc:/qml/pages/OrderCheckoutPage.qml", StackView.Immediate)
    }
}
