"""Offline contract tests. No test here invokes a product or binds a port."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zipfile

import packages
import results
import rpc
import trade
import window


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()


class PackageTests(Fixture):
    def test_choose_latest_without_fallback(self):
        repo = "owner/name"
        good = dict(head_branch="ci/beta", conclusion="success", status="completed", id=8,
                    repository={"full_name": repo}, head_repository={"full_name": repo},
                    head_sha="f" * 40, path=".github/workflows/linux.yml")
        self.assertEqual(packages.choose([good, dict(good, id=7)], repo, "linux")["run"], 8)
        for field, wrong in dict(head_branch="beta", head_repository={"full_name": "fork/name"},
                                 conclusion="failure", status="queued", id=True,
                                 head_sha="invalid", path=".github/workflows/windows.yml").items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                packages.choose([dict(good, **{field: wrong}), good], repo, "linux")
        with self.assertRaises(ValueError):
            packages.choose([], repo, "linux")

    def test_expired(self):
        with patch.dict(os.environ, GITHUB_REPOSITORY="owner/name"), patch.object(packages, "api") as api, \
                patch.object(packages, "choose", return_value={"artifact": "test", "run": 6}):
            api.side_effect = [{"workflow_runs": []}, {"artifacts": [{"name": "test", "expired": True}]}]
            with self.assertRaisesRegex(ValueError, "expired"):
                packages.resolve()
            self.assertIn("branch=ci%2Fbeta&status=success&per_page=1", api.call_args_list[0].args[0])

    def test_digest_and_name(self):
        for side, name in packages.FILES.items():
            file = self.root / name
            file.write_bytes(b"payload")
            checksum = self.root / (name + ".sha256")
            digest = hashlib.sha256(b"payload").hexdigest()
            checksum.write_text(digest + " *" + name + "\n")
            self.assertEqual(packages.verify(self.root, side), (file, digest))
            file.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                packages.verify(self.root, side)
            checksum.write_text(digest + "  other")
            with self.assertRaisesRegex(ValueError, "line"):
                packages.verify(self.root, side)

    def test_zip_inventory(self):
        def archive(names):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as z:
                for name in names:
                    z.writestr(name, b"binary")
            return data
        packages.unpack_windows(archive(["neroshop/file"]), self.root / "good")
        packages.inventory(self.root / "good", ["neroshop/file"])
        with self.assertRaisesRegex(ValueError, "missing|Missing"):
            packages.inventory(self.root / "good", ["neroshop/notthere"])
        for i, unsafe in enumerate(["/outside", "neroshop/../escape", "neroshop/.\\file",
                                    "neroshop/NUL", "neroshop/file:stream", "neroshop/FILE"]):
            with self.subTest(unsafe=unsafe), self.assertRaises(ValueError):
                packages.unpack_windows(archive(["neroshop/file", unsafe]), self.root / str(i))


class RelayTests(Fixture):
    def test_read_only(self):
        self.assertTrue(rpc.allow("/json_rpc", b'{"method":"get_version"}'))
        for target, data in [("/json_rpc", b'{"method":"unknown"}'),
                             ("/json_rpc", b'{"method":"bad","method":"get_info"}'),
                             ("/json_rpc", b'{"method":[]}'), ("/json_rpc", b"malformed"),
                             ("/get_info", b"x" * (rpc.REQUEST_LIMIT + 1)),
                             ("https://example.invalid", b""), ("/send_raw_transaction", b"")]:
            with self.subTest(target=target), patch("rpc.http.client.HTTPConnection") as conn:
                with self.assertRaises(rpc.Rejected):
                    rpc.query(target, data)
                conn.assert_not_called()

    @patch("rpc.http.client.HTTPConnection")
    def test_only_local_rpc_no_redirect(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b"unmodified"
        file = self.root / ("4" * 32 + ".req")
        rpc.write(file, b"/getblocks.bin\nrequest")
        rpc.process(file)
        self.assertFalse(file.exists())
        self.assertEqual(file.with_suffix(".res").read_bytes(), b"unmodified")
        conn.assert_called_once_with("127.0.0.1", 38081, timeout=5)
        for response.status in (302, 403, 500):
            with self.assertRaises(rpc.Rejected):
                rpc.query("/getblocks.bin", b"")
        self.assertEqual(conn.return_value.close.call_count, 4)


class EvidenceTests(Fixture):
    def test_no_results(self):
        with patch.dict(os.environ, {"PAIR": "", "GITHUB_STEP_SUMMARY": "", "DEPENDENCIES": ""}):
            self.assertEqual(results.summary(self.root), 1)
        report = json.loads((self.root / "summary.json").read_text())
        self.assertEqual(report["counts"]["pass"], 0)
        self.assertEqual(report["counts"]["fail"], 0)
        self.assertEqual(report["blocks_generated"], 0)
        self.assertLess((self.root / "summary.md").stat().st_size, 1024 * 1024)
        self.assertTrue(all(row["status"] == "not_run" for row in report["results"]))
        keys = [(row["case"], row["side"], row["step"]) for row in report["results"]]
        self.assertEqual(len(keys), len(set(keys)))
        for engine in ("wine", "native"):
            for buyer in results.SIDES:
                prefix = engine + "-" + buyer
                for flow, suffix in (("release", ""), ("refund", ""), ("direct", "-direct"),
                                     ("arbitration", "-arbitration")):
                    for item in results.FUNDED + results.FAULTS:
                        self.assertIn((prefix + suffix, "both", flow + "." + item), keys)

    def test_transitions_and_missing_shots(self):
        ev = results.Evidence(self.root, "windows-2022", "windows")
        with ev.step("open", lambda n: (ev.root / (n + ".png")).write_bytes(window.photo())):
            pass
        with ev.step("create"):
            pass
        with self.assertRaises(ValueError):
            with ev.step("register"):
                raise ValueError("sensitive user text")
        data = results.read_rows(self.root, "windows-2022", "windows")
        self.assertEqual(data["open"]["status"], "pass")
        self.assertEqual(data["create"]["status"], "fail")
        self.assertEqual(data["login"]["status"], "not_run")
        self.assertEqual(data["register"]["reason"], "ValueError")
        self.assertNotIn("sensitive", json.dumps(data))
        (ev.root / "result.json").write_text('{"steps":null}')
        data = results.read_rows(self.root, "windows-2022", "windows")
        self.assertEqual(data["evidence"]["status"], "fail")
        self.assertEqual(data["open"]["status"], "not_run")

    def test_log_safety(self):
        log = self.root / "raw"
        log.write_bytes(b"password: confidential\nseed: confidential\nCould not load the Qt platform plugin")
        self.assertEqual(window.diagnostics(log), {"platform plugin failed": 1})

    def test_mismatched_peer(self):
        sync = trade.Rendezvous(self.root, "windows")
        results.put(self.root / "key-linux.json", "different")
        with self.assertRaisesRegex(results.Observation, "disagreement"):
            sync.agree("key", "expected")
        with self.assertRaisesRegex(results.Observation, "Reused"):
            sync.exchange("key")
        (self.root / "abort-linux").touch()
        with self.assertRaisesRegex(results.Observation, "aborted"):
            sync.exchange("next")


class WindowTests(Fixture):
    @patch("window.time.sleep")
    def test_no_credentials_in_account_evidence(self, _sleep):
        ev = results.Evidence(self.root, "ubuntu-22.04", "linux")
        gui = window.Window("linux", ev)
        gui.wallet = self.root / "fresh.keys"
        gui.wallet.touch()
        entered = []

        def ask(op, **args):
            if op == "seed":
                return {"shown": 25, "count": 25}
            if op == "shot":
                return {"png": base64.b64encode(window.photo())}
            if op == "ping":
                return {"logged": True, "connected": True}
            if op == "type":
                entered.append(args["value"])
            if op == "file":
                return {"ok": True}
            if op == "dialog":
                return {"visible": False, "reason": ""}
            if op == "find":
                return {"found": [{"whole": True, "enabled": True}]}
            return {}
        gui.ask = ask
        gui.open = MagicMock()
        gui.close = MagicMock(return_value=0)
        gui.account()
        self.assertEqual(gui.open.call_count, 2)
        self.assertEqual(entered.count(gui.password), 3)
        rows = results.read_rows(self.root, "ubuntu-22.04", "linux")
        for name in results.FIRST[3:]:
            self.assertEqual(rows[name]["status"], "pass")
        self.assertNotIn(gui.password, json.dumps(ev.data))
        self.assertNotIn(str(gui.wallet), json.dumps(ev.data))

    def test_failed_login_cannot_pass(self):
        ev = results.Evidence(self.root, "windows-2022", "windows")
        gui = window.Window("windows", ev)
        gui.ask = MagicMock(return_value={"logged": False, "connected": True})
        gui.control = MagicMock()
        with self.assertRaises(results.Observation):
            gui.authenticated()

    def test_unready_wallet_stops_orders_but_exercises_faults(self):
        for live in (False, True):
            ev = results.Evidence(self.root / str(live), "wine-linux", "linux")
            gui = MagicMock(side="linux")
            gui.ev = ev
            gui.shot.side_effect = lambda n: (ev.root / (n + ".png")).write_bytes(window.photo())
            trial = trade.Trade(gui, MagicMock(), MagicMock(), "linux")
            trial.link = MagicMock(return_value={"roundtrips": 1})
            trial.listing = trial.message = MagicMock()
            trial.checkout = MagicMock(return_value=False)
            trial.fault = MagicMock()
            trial.run(live, None)
            self.assertEqual(trial.fault.call_count, len(results.FAULTS))
            gui.click.assert_not_called()
            for name in ("order", "escrow"):
                self.assertEqual(ev.rows[name]["status"], "not_run")
            self.assertEqual(ev.rows["wallet-ready"]["status"], "fail" if live else "not_run")


class OrderTests(Fixture):
    def test_bad_order(self):
        o = dict(id="o", role="seller", signed=True, total="0.010000000000",
                 payment_option="Multisig", status="New", shipping=True)
        self.assertEqual(trade.order_snapshot([o], "seller")["total_atomic"], 10**10)
        for cards in ([], [o, o], [dict(o, total="0.010000000001")], [dict(o, signed=False)],
                      [dict(o, status="Paid")], [dict(o, role="buyer")], [dict(o, shipping=False)]):
            with self.assertRaises(results.Observation):
                trade.order_snapshot(cards, "seller")
        direct = dict(o, payment_option="Finalize", escrow=False, directMatch=False, role="buyer")
        with self.assertRaises(results.Observation):
            trade.order_snapshot([direct], "buyer", "Finalize")
        trade.order_snapshot([dict(direct, directMatch=True)], "buyer", "Finalize")

    def test_escrow(self):
        snapshot = dict(escrow=True, mode="2-of-3", stage="active", phase="awaiting_deposit",
                        amount="0.01", alarm=False, finished=False, pending=False, error=False)
        trade.escrow_snapshot(snapshot, "2-of-3")
        for key, value in dict(mode="2-of-2", stage="offered", phase="halted", amount="0",
                               alarm=True, error=True, pending=True, escrow=False).items():
            with self.subTest(key=key), self.assertRaises(results.Observation):
                trade.escrow_snapshot(dict(snapshot, **{key: value}), "2-of-3")

    def test_database_is_read_only(self):
        file = self.root / "client.sqlite3"
        db = sqlite3.connect(file)
        db.execute("CREATE TABLE cart_item(listing_key TEXT, quantity INTEGER)")
        db.execute("INSERT INTO cart_item VALUES('sample',1)")
        db.commit()
        db.close()
        with self.assertRaises(sqlite3.OperationalError):
            trade.read(self.root, file.name, "DELETE FROM cart_item")
        gui = MagicMock(cfg=self.root, side="linux")
        gui.ev.data = {"case": "native-linux"}
        test = trade.Trade(gui, None, None, "linux")
        test.listing_key = trade.fingerprint("sample")
        self.assertTrue(test.cart())

    def test_fault_selection(self):
        for side in results.SIDES:
            gui = MagicMock(side=side)
            gui.ev.data = {"case": "native-linux"}
            peer = MagicMock()
            trial = trade.Trade(gui, peer, MagicMock(), "linux")
            trial.listing_key, trial.message_key = "a", "b"
            trial.kill_daemon = MagicMock()
            trial.link = MagicMock()
            trial.mapped = trial.cart = MagicMock(return_value=True)
            trial.local_key = MagicMock(return_value="a")
            trial.inbox = MagicMock()
            for fault in results.FAULTS:
                trial.fault(fault)
            self.assertEqual(gui.close.call_count, 2)
            self.assertEqual([c.kwargs["force"] for c in gui.close.call_args_list], [False, True])
            self.assertEqual(gui.login.call_count, 2)
            self.assertEqual(trial.kill_daemon.call_count, int(side == "linux"))
            self.assertEqual([c.args for c in peer.offline.call_args_list], [(True,), (False,)])
            self.assertEqual(trial.link.call_count, 5)


if __name__ == "__main__":
    unittest.main()
