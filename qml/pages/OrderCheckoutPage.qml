// This is the order confirmation/checkout page that is displayed before an order is placed
import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12

import "../components" as NeroshopComponents

Page {
    background: Rectangle {
        color: "transparent"
    }
    ColumnLayout {
        width: parent.width
        spacing: 12
        Label {
            Layout.fillWidth: true
            padding: 12
            wrapMode: Text.WordWrap
            color: NeroshopComponents.Style.darkTheme ? "#ffffff" : "#000000"
            text: qsTr("This order sends no delivery address. Shipping charges are not included. Confirm delivery details with each seller before ordering.")
        }
		Button {
			implicitWidth: parent.width
			implicitHeight: 50
			text: "Place order"
			enabled: User.logged && User.cartQuantity > 0
			font.pixelSize: 16
			background: Rectangle {
				color: "#8071a8"
			}
			onClicked: {
			    // Order notes are published as plain text. Never put a delivery address here.
				const shipping_obj = {}
				const json = JSON.stringify(shipping_obj);
				const completed = User.createOrder(json)
				messageBox.text = completed
					? qsTr("Order submitted.")
					: qsTr("Checkout could not be confirmed for all items. Check with the sellers before retrying the items left in your cart.")
				messageBox.open()
			}
		}
	}
}
