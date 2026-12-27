// This is the order confirmation/checkout page that is displayed before an order is placed
import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12

import "../components" as NeroshopComponents

Page {
    header: Label {
        padding: 12
        wrapMode: Text.Wrap
        color: NeroshopComponents.Style.darkTheme ? "#ffffff" : "#000000"
        text: qsTr("This order includes no delivery address. Shipping charges are not included. Confirm delivery details with each seller before placing your order.")
    }
    background: Rectangle {
        color: "transparent"
    }
    RowLayout {
	    width: parent.width
		Button {
			implicitWidth: parent.width
			implicitHeight: 50
			text: "Place order"
			font.pixelSize: 16
			background: Rectangle {
				color: "#8071a8"
			}
			onClicked: {
				const shipping_obj = {};
				const json = JSON.stringify(shipping_obj);
				User.createOrder(json)
			}
		}
	}
}
