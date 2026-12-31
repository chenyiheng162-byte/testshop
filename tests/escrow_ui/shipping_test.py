#!/usr/bin/env python3
"""Exercise shipping and receipt controls on the orders page without a wallet."""

import sys

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QGuiApplication

from render import ORDERS, Page, SCENARIOS, wait
from scenarios import order

app = QGuiApplication(sys.argv[:1])
SIZE = (420, 660)
SALE = order("seller", option="Finalize", direct="paid", content_id="sale", canShip=True)
PURCHASE = order(option="Finalize", direct="paid", content_id="purchase")
TRACKING = 'Post 🚚\n<em>1234</em> & <a href="https://example.invalid/">link</a>'
SHIP = "Mark as shipped"
RECEIVE = "I received it"


def update(page, **changes):
    page.user.orders[0].update(changes)
    page.user.escrowsChanged.emit()
    wait()


def named(page, name):
    item, = [i for i in page.items() if i.objectName() == name]
    return item


def badge(page):
    return named(page, "orderCard").property("statusBadgeText")


# A direct sale works even with experimental escrow disabled.
page = Page(ORDERS, SIZE, orders=[SALE.copy()], enabled=False)
assert page.button(SHIP) and page.button(SHIP).property("highlighted")
page.click(SHIP)
assert not page.user.calls and page.shows("optional")
page.click("Send update")
assert page.user.calls == [["markAsShipped", "sale", ""]]
update(page, shippingBusy=True)
assert not page.button(SHIP)
update(page, shippingBusy=False, shippingError="Try again later.")
assert page.shows("Try again later.") and page.button(SHIP)
update(page, shippingError="", shippingStatus="shipped", tracking=TRACKING, shippingPending=True)
assert badge(page) == "Shipped" and not page.button(SHIP) and not page.button(RECEIVE)
assert page.shows("offline") and not page.shows("In progress")
page.click("Edit tracking")
editor = named(page, "trackingEditor")
assert editor.property("textFormat") == Qt.PlainText and editor.property("text") == TRACKING
editor.setProperty("text", "🚚" * 128 + "X")
assert not page.button("Send update").isEnabled() and page.shows("512")
editor.setProperty("text", "🚚" * 128)
assert page.button("Send update").isEnabled()
editor.setProperty("text", "New number\n123")
assert not page.overflowing()
page.click("Send update")
assert page.user.calls[-1] == ["markAsShipped", "sale", "New number\n123"]
update(page, shippingStatus="completed", canShip=False)
assert badge(page) == "Completed" and not page.button("Edit tracking")
assert page.button("Completed (1)")
page.close()

# An update arriving while the dialog is open invalidates the old decision.
page = Page(ORDERS, SIZE, dark=False, orders=[PURCHASE.copy()], enabled=False)
assert badge(page) == "Paid" and page.shows("Older") and not page.button(RECEIVE)
update(page, shippingStatus="shipped", tracking=TRACKING, canReceive=True)
assert badge(page) == "Shipped" and page.button(RECEIVE).property("highlighted")
tracking = named(page, "orderTracking")
assert tracking.property("textFormat") == Qt.PlainText and tracking.property("text") == TRACKING
assert tracking.property("readOnly") and tracking.property("selectByMouse")
assert not page.overflowing() and not page.button(SHIP) and not page.button("Edit tracking")
page.click(RECEIVE)
assert page.shows("Payment is complete") and page.shows("only tells the seller")
assert not page.user.calls
page.click("Go back")
assert not page.user.calls
page.click(RECEIVE)
update(page, tracking="Corrected")
assert not page.button("Confirm receipt") and not page.user.calls and page.shows("Corrected")
page.click(RECEIVE)
page.click("Confirm receipt")
assert page.user.calls == [["confirmReceived", "purchase"]]
update(page, shippingStatus="completed", canReceive=False, shippingPending=True)
assert not page.button(RECEIVE) and badge(page) == "Completed" and page.shows("offline")
page.click("Completed (1)")
assert badge(page) == "Completed"
page.click("Details")
assert page.shows("Corrected")
page.close()

# Stale payment and shipping fields must never re-enable either operation.
page = Page(ORDERS, SIZE, orders=[dict(PURCHASE, shippingStatus="shipped", direct="ready",
                                     pay_amount="1", pay_address="address")])
assert not page.button(RECEIVE) and not page.qr.requests and badge(page) == "Shipped"
page.close()
page = Page(ORDERS, SIZE, orders=[SALE.copy()])
page.click(SHIP)
update(page, direct="partial")
assert not page.button("Send update") and not page.button(SHIP) and not page.user.calls
update(page, direct="paid", canShip=False)
assert not page.button(SHIP)
update(page, direct="paid", status="Cancelled", canShip=True)
assert not page.button(SHIP)
page.close()

# A shipment is never permission to release early, or proof of escrow settlement.
seller = SCENARIOS["09_paid_seller"]["escrows"][0]
page = Page(ORDERS, (1024, 760), orders=[order("seller", content_id="sale", canShip=True)], escrows=[seller])
assert page.button(SHIP).property("highlighted")
page.click(SHIP)
page.click("Send update")
assert page.user.calls == [["markAsShipped", "sale", ""]]
update(page, shippingStatus="shipped")
assert badge(page) == "Shipped" and not page.shows("You can ship")
assert page.button("Edit tracking") and page.button("Refund buyer") and page.button("Open dispute")
page.user.escrows = [dict(seller, phase="releasing", state="Release started.")]
update(page)
assert page.shows("Release started.") and page.button("Edit tracking")
page.user.escrows = [dict(seller, phase="releasing", needs_confirmation=True)]
update(page)
assert not page.button("Edit tracking") and page.button("Confirm")
for phase in ("refunding", "disputed"):
    page.user.escrows = [dict(seller, phase=phase, hint="")]
    update(page)
    assert not page.button("Edit tracking") and badge(page) != "Shipped"
page.close()

buyer = SCENARIOS["08_paid_buyer_can_release"]["escrows"][0]
page = Page(ORDERS, SIZE, orders=[order(shippingStatus="shipped", tracking=TRACKING)], escrows=[buyer])
assert badge(page) == "Shipped" and page.shows(TRACKING) and not page.button(RECEIVE)
assert page.shows("only after your order arrives") and not page.button("Approve release").property("highlighted")
page.user.escrows = SCENARIOS["16_settled"]["escrows"]
update(page)
assert badge(page) == "Completed" and page.button("Completed (1)")
page.user.escrows = [dict(page.user.escrows[0], refunded=True)]
update(page)
assert badge(page) == "Refunded" and page.button("Closed (1)")
page.close()
print("shipping_test: ok")
