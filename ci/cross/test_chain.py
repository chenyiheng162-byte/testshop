"""Exercise wallet isolation and stagenet relay policy without network access."""

import json
import os
import unittest
from unittest.mock import call, patch

import chain
import rpc


class ChainTests(unittest.TestCase):
    info = dict(status="OK", nettype="stagenet", stagenet=True, mainnet=False,
                testnet=False, synchronized=True, height=2281134)

    def test_metadata(self):
        body = json.dumps(self.info).encode()
        self.assertEqual(chain.check_info(200, body), self.info["height"])
        for status, data in ((302, body), (200, body + b" " * 65536), (200, b"[]")):
            with self.assertRaises(chain.Rejected):
                chain.check_info(status, data)
        for key in self.info:
            with self.subTest(missing=key), self.assertRaises(chain.Rejected):
                chain.check_info(200, json.dumps({k: v for k, v in self.info.items() if k != key}))
        for key, value in dict(mainnet=True, stagenet=1, testnet=True, status="BUSY",
                               nettype="fakechain", offline=True, synchronized=False, height=True).items():
            with self.subTest(conflict=key), self.assertRaises(chain.Rejected):
                chain.check_info(200, json.dumps({**self.info, key: value}))

    @patch("rpc.http.client.HTTPConnection")
    @patch("rpc.socket.getaddrinfo")
    @patch.dict(os.environ)
    def test_checked_peer_and_single_broadcast_attempt(self, resolve, connect):
        resolve.side_effect = [[(0, 0, 0, "", (addr, 38089))]
                               for addr in ("127.0.0.1", "1.2.3.4", "10.0.0.2")]
        pins = rpc.resolve()
        self.assertEqual(pins, {"node2.monerodevs.org": "1.2.3.4"})
        os.environ["CROSS_RPC_PINS"] = json.dumps(pins)
        client = connect.return_value
        client.sock.getpeername.return_value = ("1.2.3.4", 38089)
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(self.info).encode()
        row = {}
        node = rpc.Upstream(row, lambda: None)
        self.assertEqual(row["connections"], [dict(host="node2.monerodevs.org", ip="1.2.3.4", port=38089)])
        for path, data in (("/start_mining", b"{}"), ("/json_rpc", b'{"method":"generateblocks"}'),
                           ("/sendrawtransaction", b'{"tx_as_hex":"0g"}'),
                           ("/get_info?url=other", b"{}")):
            with self.assertRaises(chain.Rejected):
                node.post(path, data)
        tx = b'{"tx_as_hex":"0102","do_not_relay":false}'
        client.getresponse.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            node.post("/sendrawtransaction", tx, "linux")
        self.assertEqual(client.request.call_count, 2)
        self.assertEqual(connect.call_args_list, [call("1.2.3.4", 38089, timeout=t) for t in (6, 18)])
        self.assertEqual(len(row["broadcasts"]["linux"]), 1)
        self.assertNotIn("tx_as_hex", json.dumps(row))
        client.sock.getpeername.return_value = ("1.2.3.4", 18081)
        with self.assertRaises(chain.Rejected):
            node.post("/send_raw_transaction", tx)
        self.assertEqual(client.request.call_count, 2)

    @patch("rpc.http.client.HTTPConnection")
    @patch.dict(os.environ, {"CROSS_RPC_PINS": json.dumps(
        {"node.monerodevs.org": "1.2.3.4", "node2.monerodevs.org": "1.2.3.5"})})
    def test_reuses_connections_and_leaves_a_refusing_node(self, connect):
        def client(ip, port, timeout):
            conn = unittest.mock.MagicMock()
            conn.sock.getpeername.return_value = (ip, port)
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = json.dumps(self.info).encode()
            if ip == "1.2.3.4":
                conn.connect.side_effect = ConnectionRefusedError()
            return conn
        connect.side_effect = client
        row = {}
        node = rpc.Upstream(row, lambda: None)
        for _ in range(5):
            node.post("/get_info", b"{}")
        self.assertEqual(row["selected"], "node2.monerodevs.org")
        self.assertEqual([c.args[0] for c in connect.call_args_list], ["1.2.3.4", "1.2.3.5"])

    @patch("rpc.query")
    def test_confirmation_and_fee_bound_to_hash(self, query):
        txid = "ab" * 32
        tx = dict(tx_hash=txid, in_pool=False, block_height=self.info["height"] - 10,
                  as_json=json.dumps({"rct_signatures": {"txnFee": 7010000}}))
        confirmed = json.dumps(dict(status="OK", txs=[tx]))
        query.side_effect = [json.dumps(dict(status="OK", txs=[{**tx, "in_pool": True}])),
                             confirmed, json.dumps(self.info), confirmed, confirmed]
        self.assertEqual(rpc.confirmations(txid), 0)
        self.assertEqual(rpc.confirmations(txid), 10)
        self.assertEqual(rpc.fee(txid), 7010000)
        with self.assertRaises(chain.Rejected):
            rpc.fee("cd" * 32)

    @patch("chain.Path.is_file", return_value=True)
    @patch("chain.os.path.samefile", return_value=True)
    @patch("chain.socket.if_nameindex", return_value=[(1, "lo")])
    @patch("chain.os.geteuid", return_value=1000, create=True)
    @patch("chain.sys.platform", "linux")
    def test_loopback_only_container(self, uid, interfaces, _same, marker):
        chain._check_isolation()
        marker.return_value = False
        with self.assertRaises(chain.Rejected):
            chain._check_isolation()
        marker.return_value = True
        interfaces.return_value.append((2, "eth0"))
        with self.assertRaises(chain.Rejected):
            chain._check_isolation()
        interfaces.return_value.pop()
        uid.return_value = 0
        with self.assertRaises(chain.Rejected):
            chain._check_isolation()


if __name__ == "__main__":
    unittest.main()
