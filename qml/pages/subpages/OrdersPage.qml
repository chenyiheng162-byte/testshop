import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12

import "../../components" as NeroshopComponents

Page {
    id: ordersPage
    background: Rectangle {
        color: "transparent"
    }
    property var orders: User.logged ? User.getOrders() : []
    property bool escrowEnabled: User.logged && User.isEscrowEnabled()
    property var escrows: escrowEnabled ? User.getEscrows() : []
    property string escrowMessage: ""
    property int escrowTick: 0 // bumped when the background worker reports a change

    Connections {
        target: User
        function onEscrowsChanged() {
            ordersPage.escrows = User.getEscrows()
            ordersPage.escrowTick++
        }
    }

    function refresh() {
        orders = User.getOrders()
        escrows = escrowEnabled ? User.getEscrows() : []
    }
    function run(reason) {
        escrowMessage = reason
        refresh()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 20
        spacing: 10

        Button {
            text: qsTr("Refresh")
            onClicked: ordersPage.refresh()
        }
        Label {
            visible: ordersPage.escrowMessage.length > 0
            text: ordersPage.escrowMessage
            color: "#e05050"
        }
        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            model: ordersPage.orders
            delegate: Column {
                width: ListView.view.width
                Label {
                    text: (modelData.role === "seller" ? qsTr("Sale") : qsTr("Purchase")) + "  " + modelData.id
                    font.bold: true
                }
                Label {
                    text: modelData.total.toFixed(12) + " XMR  |  " + modelData.status + "  |  " + modelData.created_at
                }
                Label {
                    visible: text.length > 0
                    color: "#e05050"
                    text: ordersPage.escrowTick >= 0 && ordersPage.escrowEnabled ? User.escrowError(modelData.id) : ""
                }
                Button {
                    property bool busy: ordersPage.escrowTick >= 0 && ordersPage.escrowEnabled && User.isEscrowPending(modelData.id)
                    enabled: !busy
                    visible: ordersPage.escrowEnabled && modelData.role === "buyer"
                        && !ordersPage.escrows.some(function(e) { return e.order_id === modelData.id })
                    text: busy ? qsTr("Processing...") : qsTr("Open escrow (experimental)")
                    onClicked: ordersPage.run(User.escrowOpen(modelData.id))
                }
            }
        }

        Label {
            visible: ordersPage.escrowEnabled
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            font.bold: true
            text: qsTr("Escrow is experimental, do not use it with real funds. With 2-of-2, if either side disappears the funds stay locked forever.")
        }
        ListView {
            visible: ordersPage.escrowEnabled
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 8
            model: ordersPage.escrows
            delegate: Column {
                width: ListView.view.width
                Label {
                    text: modelData.order_id + "  |  " + modelData.mode + "  |  " + modelData.role + "  |  " + modelData.amount.toFixed(12) + " XMR"
                        + (modelData.arbiter_id ? qsTr("  |  dispute fee %1 XMR, arbiter %2").arg(modelData.arbiter_fee.toFixed(12)).arg(modelData.arbiter_id.substring(0, 8)) : "")
                }
                Label {
                    text: modelData.stage + (modelData.state ? ": " + modelData.state : "")
                        + (modelData.pending ? "  |  " + qsTr("Processing...") : "")
                }
                TextEdit {
                    visible: modelData.address.length > 0 && modelData.alarm.length === 0
                    readOnly: true
                    selectByMouse: true
                    color: "#808080"
                    text: modelData.address
                }
                Label {
                    visible: text.length > 0
                    color: "#e05050"
                    text: modelData.alarm ? qsTr("ALARM, do not pay or sign: ") + modelData.alarm
                        : [modelData.notice, modelData.error].filter(Boolean).join("; ")
                }
                Row {
                    spacing: 6
                    enabled: !modelData.pending
                    visible: !modelData.finished
                    Button {
                        visible: modelData.stage === "offered" && modelData.role !== "buyer"
                        text: qsTr("Accept")
                        onClicked: ordersPage.run(User.escrowAccept(modelData.order_id))
                    }
                    Button {
                        visible: modelData.stage === "offered" && modelData.role !== "buyer"
                        text: qsTr("Decline")
                        onClicked: ordersPage.run(User.escrowDecline(modelData.order_id))
                    }
                    Button {
                        visible: modelData.stage === "active" && modelData.role === "buyer" && !modelData.alarm
                        text: qsTr("Approve release")
                        onClicked: ordersPage.run(User.escrowApproveRelease(modelData.order_id))
                    }
                    Button {
                        visible: modelData.stage === "active" && modelData.role === "seller" && !modelData.alarm
                        text: qsTr("Request refund")
                        onClicked: ordersPage.run(User.escrowRequestRefund(modelData.order_id))
                    }
                    Button {
                        visible: modelData.stage === "active" && modelData.mode === "2-of-3" && modelData.role !== "arbiter" && !modelData.alarm
                        text: qsTr("Open dispute")
                        onClicked: ordersPage.run(User.escrowOpenDispute(modelData.order_id))
                    }
                    Button {
                        visible: modelData.stage === "active" && modelData.role === "arbiter" && !modelData.alarm
                        text: qsTr("Rule for buyer")
                        onClicked: ordersPage.run(User.escrowRuleDispute(modelData.order_id, true))
                    }
                    Button {
                        visible: modelData.stage === "active" && modelData.role === "arbiter" && !modelData.alarm
                        text: qsTr("Rule for seller")
                        onClicked: ordersPage.run(User.escrowRuleDispute(modelData.order_id, false))
                    }
                    Button {
                        visible: modelData.needs_confirmation
                        text: qsTr("Confirm ruling")
                        onClicked: ordersPage.run(User.escrowConfirmRuling(modelData.order_id))
                    }
                    Button {
                        visible: modelData.stage === "active" && !modelData.alarm
                        text: qsTr("Cancel pending payout")
                        onClicked: ordersPage.run(User.escrowCancelAttempt(modelData.order_id))
                    }
                }
            }
        }
    }
}
