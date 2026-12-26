import QtQuick 2.12
import QtQuick.Controls 2.12
import QtQuick.Layouts 1.12
import neroshop.OrdersModel 1.0

import "../../components" as NeroshopComponents

Page {
    id: ordersPage
    readonly property OrdersModel orders: OrdersModel {
        active: ordersPage.StackView.status === StackView.Active && !!User && User.logged
    }
    function syncCustomer() {
        orders.customerId = User && User.logged ? User.getId() : ""
    }
    Component.onCompleted: syncCustomer()
    StackView.onActivated: syncCustomer()
    Connections {
        target: User
        function onUserChanged() {
            // Invalidate the old session even when the address is the same.
            ordersPage.orders.customerId = ""
            ordersPage.syncCustomer()
        }
    }
    Connections {
        target: User
        // Asynchronous checkout can finish after this page has opened.
        ignoreUnknownSignals: true
        function onOrdersChanged() {
            if (ordersPage.orders.active) ordersPage.orders.reload()
        }
    }
    background: Rectangle {
        color: "transparent"
    }
}
