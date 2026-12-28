"""Offline funding and payment invariants. No wallet process or network."""
from contextlib import nullcontext
import json
from unittest import TestCase
from unittest.mock import MagicMock, patch

import funding
import payments
from results import Observation


class FundingTests(TestCase):
    @patch("funding.rpc.height", return_value=2281134)
    @patch("funding.donor")
    def test_only_relay_one_reviewed_batch(self, donor, height):
        seed = " ".join(["placeholder"] * 25)
        addresses = ["5" + c * 94 for c in "abcd"]
        self.assertEqual(funding.distribute("", addresses), {"skip": funding.MISSING})
        donor.assert_not_called()
        height.assert_not_called()
        txid = "f" * 64
        rpc = MagicMock()
        donor.return_value = nullcontext(rpc)
        sync = [{}, {}, {"height": 2281134}]
        rpc.side_effect = sync + [{"unlocked_balance": funding.REQUIRED - 1}]
        self.assertEqual(funding.distribute(seed, addresses), {"skip": funding.SHORT})
        self.assertEqual(rpc.call_count, 4)
        rpc.reset_mock()
        tx = dict(amount=4 * funding.OUTPUT, fee=funding.FEE_LIMIT, tx_hash=txid, tx_metadata="private")
        rpc.side_effect = sync + [{"unlocked_balance": funding.REQUIRED}, tx, {"tx_hash": txid}]
        result = funding.distribute(seed, addresses)
        self.assertNotIn("placeholder", json.dumps(result))
        self.assertNotIn("private", json.dumps(result))
        prepare, relay = rpc.call_args_list[-2:]
        self.assertTrue(prepare.kwargs["do_not_relay"])
        self.assertEqual(prepare.kwargs["destinations"],
                         [dict(address=a, amount=15_000_000_000) for a in addresses])
        self.assertEqual(relay.args, ("relay_tx",))
        self.assertEqual(result["txid"], txid)


class PaymentTests(TestCase):
    def test_recovery_rejects_second_broadcast_or_different_history(self):
        p = payments.Purchase(MagicMock(side="windows"), None, None, "linux", "release")
        p.broadcasts, p.baseline = ["funding", "payment"], 1
        p.check_broadcast({})
        p.broadcasts.append("second")
        with self.assertRaisesRegex(Observation, "exactly one"):
            p.check_broadcast({})
        tx = dict(incoming=False, amount=funding.PRICE, txid="original")
        with self.assertRaisesRegex(Observation, "Duplicate"):
            payments.outgoing({"transfers": [tx, dict(tx, txid="second")]})

    @patch("payments.confirmed", return_value=10)
    @patch("payments.rpc.fee", return_value=12345)
    @patch("payments.ready")
    def test_ruling_checks_net_credit_and_arbiter_in_same_transaction(self, ready, fee, depth):
        w, arb = MagicMock(side="linux"), MagicMock()
        p = payments.Purchase(w, None, MagicMock(), "linux", "arbitration")
        p.arbiter = arb
        p.escrow, p.receipt, p.txid, p.outcome = True, "ruling", "payment", "ruling:seller"
        p.order, p.message_key, p.local, p.fee = {"order": "id"}, "message", "buyer", 101
        p.resume = p.participants = p.persisted = p.inspect_order = p.mapped = MagicMock()
        rows = {}
        p.step = lambda name: nullcontext(rows.setdefault(name, {}))
        buyer = dict(address="buyer", unlocked=funding.OUTPUT - funding.PRICE - 101, transfers=[
            dict(incoming=True, txid="batch", amount=funding.OUTPUT),
            dict(incoming=False, txid=p.txid, amount=funding.PRICE)])
        reward = dict(unlocked=50_000_000, transfers=[dict(incoming=True, txid=p.receipt, amount=50_000_000)])
        ready.side_effect = lambda window: reward if window is arb else buyer
        p.finish("batch", 1)
        self.assertEqual(rows["settlement"]["received_atomic"], 9_949_987_655)
        self.assertEqual(rows["agreement"]["payout"], "ruling")
        self.assertTrue(any(c.args == (arb,) for c in ready.call_args_list))
        self.assertFalse(payments.credit(reward, "unrelated", 50_000_000))
