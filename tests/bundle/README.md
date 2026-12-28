# Display comparisons

The lab has no Monero daemon. The private seed serves the marketplace only.
Both `wallet` and `themes` push WalletPage directly, bypassing the Funds
button's connection check. Opening the page offline is expected to abort
on main (92b5dc32) and the display-only build while reading transfers.
The wallet form and theme checks need the wallet session fix before they
can finish. Rerun both walks after integration, without supplying a fake
daemon. A disconnected driver is not a passing UI check.

Run `python3 tests/bundle/walk/fallback_test.py` offline to check the
catalog navigation and all six thumbnail assertions. The real walk also
needs Qt to resolve the visible items and load the images.
