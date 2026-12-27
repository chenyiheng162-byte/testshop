"""SOCKS5 stand-ins. Run as a sibling to local.py. No sockets or daemons."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from local import LocalNetwork, connect_socks, require_isolation

NAME = b'b' * 56 + b'.onion'
PORT = 22013
LOOPBACK = ('127.2.1.14', PORT)
ROUTES = {(NAME.decode(), PORT): LOOPBACK}
GREETING_OK = b'\x05\x00'


def stream(data):
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    return reader


def packet(host=NAME, port=PORT):
    greeting, connect = b'\x05\x01\x00', b'\x05\x01\x00\x03'
    return greeting + connect + bytes([len(host)]) + host + port.to_bytes(2, 'big')


class Sink(bytearray):
    closed = False
    write = bytearray.extend

    def close(self):
        self.closed = True

    async def drain(self):
        pass


class RelayTest(unittest.IsolatedAsyncioTestCase):
    @patch('asyncio.open_connection')
    async def test_tor_probe(self, dial):
        reply = Sink()
        await connect_socks(stream(b''), reply, ROUTES)
        self.assertEqual(reply, b'')
        dial.assert_not_called()

    @patch('asyncio.open_connection')
    async def test_unknown_name_or_port(self, dial):
        for invalid in (packet(b'a' * 56 + b'.onion'), packet(port=PORT + 1)):
            network = LocalNetwork(1)
            network.routes = ROUTES
            reply = Sink()
            await network.relay(stream(invalid), reply)
            with self.assertRaisesRegex(RuntimeError, 'unrecognized destination'):
                network.check()
            self.assertTrue(reply.closed)
            self.assertEqual(reply, GREETING_OK)
        dial.assert_not_called()

    @patch('asyncio.open_connection')
    async def test_peer_offline(self, dial):
        dial.side_effect = ConnectionRefusedError()
        reply = Sink()
        await connect_socks(stream(packet()), reply, ROUTES)
        dial.assert_awaited_once_with(*LOOPBACK)
        self.assertEqual(reply, GREETING_OK + b'\x05\x05\x00\x01' + bytes(6))

    @patch('asyncio.open_connection')
    async def test_two_way_relay(self, dial):
        upstream, downstream = Sink(), Sink()
        dial.return_value = (stream(b'answer' * 11000), upstream)
        await connect_socks(stream(packet() + b'query' * 14000), downstream, ROUTES)
        dial.assert_awaited_once_with(*LOOPBACK)
        self.assertEqual(downstream, GREETING_OK + b'\x05\x00\x00\x01' + bytes(6) + b'answer' * 11000)
        self.assertEqual(upstream, b'query' * 14000)
        self.assertTrue(upstream.closed)

    async def test_replace_connection_after_timeout(self):
        network = LocalNetwork(1)
        reader, writer = asyncio.StreamReader(), Sink()
        network.ipc[1] = (LOOPBACK, (reader, writer))
        replacement = (stream(b'\x1a\x02\x08\x0b'), Sink())
        network.wait_for_socket = AsyncMock(return_value=replacement)
        with self.assertRaises(asyncio.TimeoutError):
            await network.request(1, 'get', {'key': 'a' * 64}, 0.001)
        self.assertTrue(writer.closed)
        network.wait_for_socket.assert_awaited_once_with(LOOPBACK)
        reader.feed_data(b'\x1a\x02\x08\x09')
        code, _ = await network.request(1, 'get', {'key': 'b' * 64}, 1)
        self.assertEqual(code, 11)
        await network.close()

    @patch('resource.setrlimit')
    @patch('resource.getrlimit', return_value=(4096, 65536))
    @patch('socket.if_nameindex')
    @patch('os.readlink', return_value='new')
    async def test_require_fresh_loopback_only_namespace(self, ns, links, limits, update):
        links.return_value = [(1, 'lo')]
        for env in ({}, {'LAB_PARENT_NET': 'new'}):
            with patch.dict('os.environ', env, clear=True), self.assertRaises(RuntimeError):
                require_isolation()
        with patch.dict('os.environ', {'LAB_PARENT_NET': 'old'}, clear=True):
            links.return_value.append((2, 'eth0'))
            with self.assertRaises(RuntimeError):
                require_isolation()
            update.assert_not_called()
            links.return_value.pop()
            require_isolation()
            update.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
