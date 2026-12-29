#!/usr/bin/env python3
"""A direct order with its own address: what the buyer and the seller are told, and when the page reloads."""

import sys

from PyQt5.QtGui import QGuiApplication

from render import ORDERS, Page, wait
from scenarios import ADDRESS, PAY_AMOUNT, order

app = QGuiApplication(sys.argv[:1])
SIZE = (540, 640)


def direct(role, **extra):
    return order(role, option="Finalize", **extra)


def seller(state, address=ADDRESS, received="0.000000000000"):
    return direct("seller", pay_amount=PAY_AMOUNT, own_address=address, payment_state=state, received=received)


def shows(record, *texts, enabled=False):
    page = Page(ORDERS, SIZE, orders=[record], enabled=enabled)
    for text in texts:
        assert page.shows(text), (text, record)
    return page


# No address yet: nothing to pay, with escrow on or off
for enabled in (False, True):
    page = shows(direct("buyer", awaiting_address=True), "Waiting for the seller’s payment address.",
                 "Do not pay yet.", enabled=enabled)
    assert not page.shows(ADDRESS) and not page.shows("Send exactly")

# The seller sent it while the page is open
page.user.orders = [direct("buyer", pay_amount=PAY_AMOUNT, pay_address=ADDRESS)]
page.user.ordersChanged.emit()
wait(120)
assert page.shows("Send exactly %s XMR once." % PAY_AMOUNT) and page.shows(ADDRESS)
assert not page.shows("Waiting for the seller")

shows(seller("none", address=""), "No payment seen yet. Do not ship yet.", "Your wallet is making an address for this order.")
shows(seller("none"), "No payment seen yet. Do not ship yet.", "This order has its own address: " + ADDRESS)
shows(seller("short", received="1.000000000000"), "Only 1 of %s XMR has arrived. Do not ship yet." % PAY_AMOUNT)
shows(seller("pending", received=PAY_AMOUNT), "Payment seen, not confirmed yet. Do not ship yet.")
paid = shows(seller("paid", received=PAY_AMOUNT), "Paid to this order’s address.")
assert not paid.shows("Do not ship")

# An order from an older version is paid to the main address, as before
shows(direct("seller", pay_amount=PAY_AMOUNT), "Before shipping, check your wallet for %s XMR." % PAY_AMOUNT,
      "The buyer pays your main address directly.")
print("direct_address_test: ok")
