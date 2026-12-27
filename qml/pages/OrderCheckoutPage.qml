// This is the order confirmation/checkout page that is displayed before an order is placed
import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12

import "../components" as NeroshopComponents

Page {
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
			    // There is no address form yet, and order notes are published as plain text
			    const shipping_obj = {};
				const json = JSON.stringify(shipping_obj);
				User.createOrder(json)
			}
		}
	}
}
