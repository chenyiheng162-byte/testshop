// This is the order confirmation/checkout page that is displayed before an order is placed
import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12

import "../components" as NeroshopComponents

Page {
    background: Rectangle {
        color: "transparent"
    }
    id: checkoutPage
    property color textColor: NeroshopComponents.Style.darkTheme ? "#ffffff" : "#000000"
    ColumnLayout {
	    width: parent.width
		ComboBox {
			id: paymentOptionBox
			visible: User.isEscrowEnabled()
			Layout.fillWidth: true
			model: [qsTr("Escrow, 2-of-3 with an arbiter (experimental)"), qsTr("Multisig, 2-of-2, no arbiter (experimental)")]
			onCurrentIndexChanged: lockAccepted.checked = false
		}
		Label {
			visible: paymentOptionBox.visible
			Layout.fillWidth: true
			wrapMode: Text.Wrap
			color: checkoutPage.textColor
			text: qsTr("Escrow is experimental, do not use it with real funds.")
		}
		Label {
			visible: paymentOptionBox.visible && paymentOptionBox.currentIndex === 1
			Layout.fillWidth: true
			wrapMode: Text.Wrap
			color: "#e05050"
			font.bold: true
			text: qsTr("2-of-2 has no arbiter. If either side disappears or refuses to sign, the money stays locked forever and nobody can recover it.")
		}
		CheckBox {
			id: lockAccepted
			visible: paymentOptionBox.visible && paymentOptionBox.currentIndex === 1
			palette.windowText: checkoutPage.textColor
			text: qsTr("I accept that the money can be locked forever")
		}
		Button {
			Layout.fillWidth: true
			implicitHeight: 50
			text: "Place order"
			enabled: !lockAccepted.visible || lockAccepted.checked
			contentItem: Text {
				text: parent.text
				font: parent.font
				color: parent.enabled ? "#ffffff" : "#d0d0d0"
				horizontalAlignment: Text.AlignHCenter
				verticalAlignment: Text.AlignVCenter
			}
			font.pixelSize: 16
			background: Rectangle {
				color: parent.enabled ? "#8071a8" : "#555555"
			}
			onClicked: {
			    const shipping_obj = {
			        // name(first, last)
			        name: "Jack", // first, last
			        // address1(street, p.o box, company name, etc.)
			        address: "12 Robot Street",
			        // address2(apt number, suite, unit, building, floor, etc.)
		            apt_number: "",//// suite = apt_number, unit = apt_number, building = apt_number, floor = apt_number,
		            city: "Boston",
		            state: "Massachusetts",//// province: state, region: state,		            
		            zip_code: "02115",//// postal_code: zip_code,
		            // notes - should be placed outside shipping_obj
		            //notes: "" // any additional notes like delivery instructions or contact information
			    };
				const json = JSON.stringify(shipping_obj);
				orderFailed.visible = !User.createOrder(json, paymentOptionBox.visible ? paymentOptionBox.currentIndex : 0)
			}
		}
		Label {
			id: orderFailed
			visible: false
			Layout.fillWidth: true
			wrapMode: Text.Wrap
			color: "#e05050"
			text: qsTr("Not everything was ordered. What is missing is still in your cart, the log says why. Look at your orders before you try again.")
		}
	}
}
