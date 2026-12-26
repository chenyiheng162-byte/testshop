#!/usr/bin/env python3
"""What a click costs and what it tells the user. No screenshots."""

import sys

from PyQt5.QtGui import QGuiApplication

from render import CHECKOUT, ORDERS, SCENARIOS, Page

app = QGuiApplication(sys.argv[:1])

page = Page(ORDERS, (1024, 600), **SCENARIOS["08_paid_buyer_can_release"])
reads = page.user.order_reads
page.click("Approve release")
page.click("Yes, do it")
assert page.user.calls, "the click did nothing"
assert page.user.order_reads == reads, "an escrow click reads all orders from the network again"
page.close()

for failure in ("", "not sent"):
    page = Page(CHECKOUT, (1024, 600), failure=failure)
    page.click("Place order")
    assert page.user.calls, "no order was placed"
    assert page.shows("Not everything was ordered") == bool(failure), "a failed order is not reported"
    page.close()
print("clicks_test: ok")
