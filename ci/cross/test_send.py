"""Offline checks for payment controls and one-shot submission."""
import unittest
from unittest.mock import MagicMock

import send
from results import Observation


class SendTests(unittest.TestCase):
    def test_wrong_prefill_stops_before_transfer(self):
        w = MagicMock()
        w.ask.return_value = dict(address="5" + "a" * 94, connected=True, synced=True, daemon_synced=True,
                                  unlocked="0.012", transfers=[], pending=False)
        destination = "5" + "b" * 94
        fields = {"paymentAddress": destination, "orderAmount": "0.01 XMR", "paymentSendButton": "",
                  "addressField": destination, "amountField": "0.010000000001", "sendButton": ""}

        def find(id, **query):
            if id not in fields or any(fields[id] != expected for expected in query.values()):
                return []
            return [dict(enabled=True, filled=True)]
        w.find.side_effect = find
        with self.assertRaisesRegex(Observation, "differs from order"):
            send.pay(w, destination, 10**10, False)
        w.click.assert_called_once_with(id="paymentSendButton")
        w.ask.assert_called_once_with("wallet")

    def test_ambiguous_broadcast_does_not_repeat_password_confirmation(self):
        w = MagicMock()
        reasons = iter(("Please enter your wallet password", "The payment may have been sent.", ""))
        clicks = []

        def ask(op, **query):
            if op == "dialog":
                reason = next(reasons)
                return dict(visible=bool(reason), reason=reason)
            if op == "find":
                return dict(found=[dict(enabled=True, whole=True)])
            if op == "click":
                clicks.append(query["text"])
        w.ask.side_effect = ask
        self.assertEqual(send.payment_result(w), "unknown")
        self.assertEqual(clicks, ["OK", "Close"])
