"""Exercise the stagenet gate without invoking a daemon or making a connection."""

import json
import unittest
from unittest.mock import call, patch

import chain


class ChainTests(unittest.TestCase):
    info = dict(status="OK", nettype="stagenet", stagenet=True, mainnet=False,
                testnet=False, offline=True, untrusted=False, height=1,
                was_bootstrap_ever_used=False, bootstrap_daemon_address="",
                incoming_connections_count=0, outgoing_connections_count=0)

    def test_metadata(self):
        body = json.dumps(self.info).encode()
        chain.check_info(200, body)
        for status, data in ((302, body), (200, body + b" " * 65536), (200, b"[]")):
            with self.assertRaises(chain.Rejected):
                chain.check_info(status, data)
        for key in self.info:
            with self.subTest(missing=key), self.assertRaises(chain.Rejected):
                chain.check_info(200, json.dumps({k: v for k, v in self.info.items() if k != key}))
        for key, value in dict(mainnet=True, stagenet=1, testnet=True, status="BUSY",
                               nettype="fakechain", offline=False, untrusted=True, height=True,
                               incoming_connections_count=1, outgoing_connections_count=1,
                               was_bootstrap_ever_used=True, bootstrap_daemon_address="upstream").items():
            with self.subTest(conflict=key), self.assertRaises(chain.Rejected):
                chain.check_info(200, json.dumps({**self.info, key: value}))

    @patch("chain.genesis")
    def test_zero_generation_regardless_of_rpc(self, probe):
        absent = chain.preflight()
        probe.assert_not_called()
        accepted = chain.preflight("dummy")
        probe.side_effect = OSError("sensitive")
        rejected = chain.preflight("dummy")
        self.assertNotIn("sensitive", json.dumps(rejected))
        for state, result in (("not_run", absent), ("pass", accepted), ("fail", rejected)):
            self.assertEqual(result["probe"]["status"], state)
            self.assertEqual(result["status"], "not_run")
            self.assertEqual(result["blocks_generated"], 0)
            self.assertGreaterEqual(result["coinbase_maturity"], 60)

    @patch("chain.os.sched_getaffinity", return_value={1, 3}, create=True)
    @patch("chain._check_isolation")
    @patch("chain.os.access", return_value=True)
    @patch("chain._owns_rpc", return_value=True)
    @patch("chain.http.client.HTTPConnection")
    @patch("chain.subprocess.Popen")
    def test_only_read_local_metadata_and_close(self, popen, connect, _owns, _access, _net, _affinity):
        # The executable is intercepted. No wallet or daemon is required.
        daemon = popen.return_value
        daemon.poll.return_value = None
        client = connect.return_value
        reply = client.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps(self.info).encode()
        with chain.genesis(__file__) as url:
            self.assertEqual(url, "http://127.0.0.1:38081")
            daemon.terminate.assert_not_called()
        args = popen.call_args.args[0]
        self.assertEqual(args[:3], ["/usr/bin/taskset", "-c", "1"])
        for flag in ("--stagenet", "--offline", "--no-igd", "--no-zmq", "--restricted-rpc"):
            self.assertIn(flag, args)
        for flag in ("--rpc-bind-ip", "--p2p-bind-ip"):
            self.assertEqual(args[args.index(flag) + 1], "127.0.0.1")
        self.assertNotIn("--regtest", args)
        self.assertEqual(connect.call_args_list, [call("127.0.0.1", 38081, timeout=4)] * 2)
        request = call("POST", "/get_info", b"{}", {"Content-Type": "application/json"})
        self.assertEqual(client.request.call_args_list, [request] * 2)
        self.assertEqual(client.close.call_count, 2)
        daemon.terminate.assert_called_once()
        reply.status = 302
        self.assertEqual(chain.preflight(__file__)["probe"]["status"], "fail")
        self.assertEqual(daemon.terminate.call_count, 2)
        self.assertEqual(client.request.call_count, 3)
        reply.status = 200
        with self.assertRaisesRegex(chain.Rejected, "genesis"):
            with chain.genesis(__file__):
                reply.read.return_value = json.dumps({**self.info, "height": 2}).encode()
        self.assertEqual(daemon.terminate.call_count, 3)

    @patch("chain.Path.is_file", return_value=True)
    @patch("chain.os.path.samefile", return_value=True)
    @patch("chain.socket.if_nameindex", return_value=[(1, "lo")])
    @patch("chain.os.geteuid", return_value=1000, create=True)
    @patch("chain.sys.platform", "linux")
    def test_loopback_only_container(self, uid, _interfaces, _same, marker):
        chain._check_isolation()
        marker.return_value = False
        with self.assertRaises(chain.Rejected):
            chain._check_isolation()
        marker.return_value = True
        uid.return_value = 0
        with self.assertRaises(chain.Rejected):
            chain._check_isolation()

    @patch("chain.subprocess.Popen")
    @patch("chain.socket.if_nameindex", return_value=[(1, "lo"), (2, "eth0")])
    @patch("chain.os.path.samefile", return_value=False)
    @patch("chain.os.geteuid", return_value=1000, create=True)
    @patch("chain.sys.platform", "linux")
    def test_refuse_other_interfaces(self, _uid, _same, _interfaces, popen):
        result = chain.preflight("dummy")
        popen.assert_not_called()
        self.assertIn("namespace", result["probe"]["reason"])


if __name__ == "__main__":
    unittest.main()
