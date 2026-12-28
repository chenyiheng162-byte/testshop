"""No listener, resolver or network needed: use scripted daemon byte streams."""
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import peer


class Wire(io.BytesIO):
    def __init__(self, data=b""):
        super().__init__(data)
        self.sent = []

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, n):
        return self.read(min(3, n))  # Deliberately fragment frames.

    def settimeout(self, _):
        pass


def handshake(host, port=peer.P2P):
    return b"\x05\x02\x00\x02\x05\x01\x00\x03" + bytes([len(host)]) + host + struct.pack(">H", port)


def query(host, method=b"ping", tid=b"1234abcd"):
    q = peer._field(1, b"1.0") + peer._field(2, method)
    q += peer._field(3, b"x" * 128) + peer._field(4, tid)
    return peer._frame(host, peer.P2P, peer._field(1, q))


class PeerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.left, self.right = (peer.Peer(root / s, root / "shared", s)
                                 for s in ("linux", "windows"))
        for side in (self.left, self.right):
            side.outbox.mkdir(parents=True)
            side.offline(False)
            side.port = peer.P2P
            (side.outbox / "ready").touch()
            side.sink = Wire()
        guard = patch("peer.socket.socket", side_effect=AssertionError("network forbidden"))
        guard.start()
        self.addCleanup(guard.stop)

    def test_seed_waits_for_the_other_daemon(self):
        (self.right.outbox / "ready").unlink()
        stream = Wire(handshake(peer.BOOT_LABEL) + query(self.left.host, b"find_node"))
        self.left._session(stream, False)
        self.assertNotIn(self.left.other, stream.sent[2])

    def test_seed(self):
        a = self.left
        stream = Wire(handshake(peer.BOOT_LABEL) + query(a.host) + query(a.host, b"find_node"))
        a._session(stream, False)
        self.assertEqual(stream.sent[0], b"\x05\x00")
        self.assertNotIn(a.other, stream.sent[2])
        self.assertIn(a.other, stream.sent[3])
        self.assertEqual(peer._parse(stream.sent[3], peer.BOOT_LABEL)[1],
                         ("response", b"", b"1234abcd"))
        self.assertEqual(a.stats()["seed_replies"], 2)
        self.assertEqual(a.stats()["sent"], 0)
        self.assertEqual(a.stats()["roundtrips"], 0)
        self.right.offline(True)
        stream = Wire(handshake(peer.BOOT_LABEL) + query(a.host, b"find_node"))
        a._session(stream, False)
        self.assertNotIn(a.other, stream.sent[2])

    def test_forward_both_ways(self):
        for a, b in [(self.left, self.right), (self.right, self.left)]:
            frame = query(a.host, b"get")
            a._session(Wire(handshake(b.host) + frame), False)
            b._drain()
            self.assertEqual(b.sink.sent[-1], frame)
            self.assertEqual(a.stats()["requests"]["get"], 1)
            self.assertEqual(a.stats()["roundtrips"], 0)
            response = peer._field(1, b"1.0") + peer._field(3, b"1234abcd")
            reply = peer._frame(b.host, peer.P2P, peer._field(2, response))
            b._session(Wire(reply + reply), True)
            a._drain()
            self.assertEqual(a.sink.sent[-2:], [reply, reply])
            self.assertEqual(a.stats()["roundtrips"], 1)
            self.assertFalse(list(b.outbox.glob("*.pkt")))

    def test_partition_discards_backlog_and_new_packets(self):
        a, b = self.left, self.right

        def send(side):
            side._session(Wire(handshake(side.other) + query(side.host)), False)

        send(a)
        send(b)
        b.offline(True)
        send(a)
        send(b)
        b.offline(False)
        for side in (a, b):
            side._drain()
            self.assertEqual(side.stats()["dropped"], 2)
            self.assertEqual(side.sink.sent, [])
        send(a)
        b._drain()
        self.assertEqual(b.stats()["received"], 1)

    def test_ipc_query(self):
        error = peer._field(3, b"\x08\x02" + peer._field(2, b"Key not found"))
        key = b"f" * 64
        wire = Wire(error)
        wire.connect = lambda addr: self.assertEqual(addr, (peer.IP, 50880))
        with patch("peer.socket.socket", return_value=wire):
            self.assertTrue(peer._lookup(key))
        self.assertIn(key, wire.sent[0])
        self.assertEqual(peer._header(wire.sent[0]), ("query", b"get", b"probe"))

    def test_link_probe_requires_specific_reply(self):
        a, b = self.left, self.right

        def lookup(key, reply_tid=b"probe123"):
            args = peer._field(1, b"key") + peer._field(2, key)
            q = peer._field(1, b"1.0") + peer._field(2, b"get_providers")
            q += peer._field(3, args) + peer._field(4, b"probe123")
            request = peer._frame(a.host, peer.P2P, peer._field(1, q))
            a._session(Wire(handshake(b.host) + request), False)
            if not a.stats()["offline"]:
                b._drain()
                reply = peer._field(1, b"1.0") + peer._field(3, reply_tid)
                response = peer._frame(b.host, peer.P2P, peer._field(2, reply))
                b._session(Wire(response), True)
                a._drain()
            return True

        with patch("peer._lookup", side_effect=lookup):
            self.assertTrue(a.probe())
            a.offline(True)
            self.assertFalse(a.probe())
            self.assertTrue(a.probe(False))
            a.offline(False)
            self.assertTrue(a.probe())
        with patch("peer._lookup", side_effect=lambda key: lookup(key, b"mismatch")):
            self.assertFalse(a.probe())
        with patch("peer._lookup", return_value=True):
            self.assertFalse(a.probe(False))
            self.assertFalse(a.probe())

    def test_daemon_restart(self):
        a, b = self.left, self.right
        frame = query(b.host)
        with patch.object(a.sink, "sendall", side_effect=ConnectionResetError):
            a._deliver(frame)
        self.assertIsNone(a.sink)
        self.assertEqual(a.stats()["received"], 0)
        seed = peer._frame(a.host, peer.P2P + 1, query(a.host)[62:])
        a._session(Wire(handshake(peer.BOOT_LABEL) + seed), False)
        with patch("peer.socket.socket") as factory, patch.object(a, "_watch"):
            a._deliver(frame)
            factory.return_value.connect.assert_called_once_with((peer.IP, peer.P2P + 1))
            factory.return_value.sendall.assert_called_once_with(frame)
            self.assertEqual(a.stats()["received"], 1)

    def test_refuses_unknown_hosts_and_bad_frames(self):
        a = self.left
        for data in (
            handshake(a.other, 443), handshake(b"example.invalid"),
            handshake(a.host), handshake(b"a" * 56 + b".onion"),
            handshake(a.other) + query(a.other),
            handshake(a.other) + struct.pack(">I", peer.LIMIT + 1),
            handshake(a.other) + peer._frame(a.host, 1, b"x"),
            handshake(a.other) + peer._frame(a.host, peer.P2P, b"\x0a\x80"),
            handshake(peer.BOOT_LABEL) + query(a.host, b"put"),
        ):
            previous = a.stats()["denied"]
            a._session(Wire(data), False)
            self.assertEqual(a.stats()["denied"], previous + 1)
        self.assertEqual(a.stats()["sent"], 0)
        self.assertEqual(a.stats()["seed_replies"], 0)


if __name__ == "__main__":
    unittest.main()
