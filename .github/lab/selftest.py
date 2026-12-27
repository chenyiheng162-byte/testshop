"""Run the benchmark against in-memory stand-ins. No subprocesses or TCP sockets."""

import asyncio
import io
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import bench
import local
import wire


NODES = 60
KEYS = 300


class FakeDaemons:
    """Synthetic processes, IPC and four fixed copies per key. No DHT simulation."""

    def __init__(self, subnet=0):
        self.subnet = subnet
        self.hosts = {}
        self.listeners = {}
        self.ipc = {}
        self.active = set()
        self.killed = set()
        self.records = {}
        self.writers = {}
        self.reads = {"online": {}, "half": {}}

    async def listen(self, handler, ip, port):
        assert ip == "127.0.0.1" and port not in self.listeners
        listener = Mock(wait_closed=AsyncMock())
        self.listeners[port] = listener
        return listener

    def launch(self, command, *, env, cwd, **kwargs):
        index = len(self.hosts)
        assert index == 0 or 0 in self.active
        assert cwd.resolve() == Path(env["HOME"])
        assert cwd.name == f"node-{index:03}"
        hostname = cwd / ".config/neroshop/tor/hidden_service_1/hostname"
        host = hostname.read_text().strip()
        assert len(host) == 62 and host.endswith(".onion")
        assert all(host != h for h, _ in self.hosts.values())
        ipc, dht, socks = bench.ports(index)
        assert command[1:] == ["--network=tor", f"--socks-port={socks}"]
        assert socks in self.listeners
        assert int(env["LAB_IPC"]) == ipc and int(env["LAB_DHT"]) == dht
        assert env["LAB_IP"] == f"127.2.{self.subnet}.{index + 1}"
        self.ipc[env["LAB_IP"], ipc if index else dht] = index
        self.hosts[index] = host, dht
        self.active.add(index)
        return Mock(poll=lambda: None if index in self.active else -9,
                    kill=lambda: self.active.remove(index))

    async def connect(self, ip, port):
        index = self.ipc[ip, port]
        assert index in self.active
        reader = asyncio.StreamReader()

        def receive(frame):
            assert index != 0 and index in self.active
            query = list(wire.fields(dict(wire.fields(frame))[1]))
            envelope = dict(query)
            assert envelope[1] == b"1.0"
            args = {}
            for tag, entry in query:
                if tag == 3:
                    item = dict(wire.fields(entry))
                    args[item[1].decode()] = item[2].decode()
            result = self.request(index, envelope[2].decode(), args)
            if result is None:
                reader.feed_data(MISSING)
                return
            data = b"".join(wire.field(1, wire.field(1, k) + wire.field(2, v))
                            for k, v in result.items())
            response = wire.field(1, "1.0") + wire.field(2, data) + wire.field(3, envelope[4])
            reader.feed_data(wire.field(2, response))

        return reader, Mock(write=receive, drain=AsyncMock(), close=reader.feed_eof)

    def request(self, index, method, args):
        key = args["key"]
        if key == "status":
            assert method == "get"
            host, port = self.hosts[index]
            return {"host": host, "port": str(port), "connected_peers": "10"}
        assert len(key) == 64 and int(key, 16) >= 0
        if method == "put":
            assert len(self.active) == NODES + 1 and key not in self.records
            assert json.loads(args["value"])["metadata"] == "order"
            copies = {1 + (index - 1 + n) % NODES for n in range(4)}
            self.records[key] = args["value"], copies
            self.writers[key] = index
            return {}
        assert method == "get" and len(self.records) == KEYS
        self.killed = set(self.hosts) - self.active
        assert len(self.killed) in (0, NODES // 2) and 0 not in self.killed
        reads = self.reads["half" if self.killed else "online"]
        assert key not in reads
        reads[key] = index
        value, copies = self.records[key]
        return None if copies.isdisjoint(self.active) else {"value": value}


class DriverTest(unittest.IsolatedAsyncioTestCase):
    async def run_fixture(self, name, fixture):
        with ExitStack() as stack:
            tmp = stack.enter_context(tempfile.TemporaryDirectory(dir=Path(__file__).parent))
            root = Path(tmp)
            stack.enter_context(patch.object(local.subprocess, "Popen", fixture.launch))
            stack.enter_context(patch.object(asyncio, "start_server", fixture.listen))
            stack.enter_context(patch.object(asyncio, "open_connection", fixture.connect))
            pause = stack.enter_context(patch.object(asyncio, "sleep", AsyncMock()))
            binary = root / "build" / "neroshopd"
            (root / "LAB_REVISION").write_text("fixture-" + name)
            network = local.LocalNetwork(fixture.subnet)
            try:
                result = await bench.run_case(name, binary, root / "run", NODES, KEYS, 7331,
                                              network, settle=5)
            finally:
                self.assertFalse(fixture.active)
                for listener in fixture.listeners.values():
                    listener.close.assert_called_once()
                    listener.wait_closed.assert_awaited_once()
            self.assertGreaterEqual(pause.await_count, 2)
            self.assertEqual(result["revision"], "fixture-" + name)
            self.assertEqual(json.loads((root / "run/summary.json").read_text()),
                             json.loads(json.dumps(result)))
            requests = (root / "run/requests.jsonl").read_text().splitlines()
            self.assertEqual(len(requests), 3 * KEYS)
            return result

    async def test_both_cases(self):
        previous = None
        for subnet, name in enumerate(("main", "lookup")):
            fixture = FakeDaemons(subnet)
            result = await self.run_fixture(name, fixture)
            self.assertEqual(result["put"]["ok"], KEYS)
            self.assertEqual(result["put"]["ok_5s"], KEYS)
            self.assertEqual(result["put"]["rate_5s"], 1)
            self.assertEqual(len(fixture.hosts), NODES + 1)
            self.assertEqual(len(fixture.killed), NODES // 2)
            self.assertEqual(set(result["offline"]), fixture.killed)
            lost = sum(copies <= fixture.killed for _, copies in fixture.records.values())
            self.assertGreater(lost, 0)
            for phase, hits in (("online", KEYS), ("half", KEYS - lost)):
                self.assertEqual(len(fixture.reads[phase]), KEYS)
                self.assertGreater(len(set(fixture.reads[phase].values())), 1)
                self.assertEqual(result[phase]["hits"], hits)
                self.assertAlmostEqual(result[phase]["rate"], hits / KEYS)
                self.assertEqual(result[phase]["timeouts"], 0)
                self.assertEqual(result[phase]["mismatch"], 0)
            for key, writer in fixture.writers.items():
                readers = {fixture.reads["online"][key], fixture.reads["half"][key]}
                self.assertEqual(len(readers), 2)
                self.assertNotIn(writer, readers)
            plan = fixture.writers, fixture.records, fixture.reads, fixture.killed
            if previous is not None:
                self.assertEqual(previous, plan)
            previous = plan
            print(f"fixture only, {name}: {KEYS} keys, {lost} without a surviving copy")

    async def test_failed_start_cleanup(self):
        class FailedStart(FakeDaemons):
            def launch(self, *args, **kwargs):
                if len(self.hosts) == 2:
                    raise RuntimeError("fixture startup failed")
                return super().launch(*args, **kwargs)
        fixture = FailedStart()
        with self.assertRaisesRegex(RuntimeError, "fixture startup failed"):
            await self.run_fixture("main", fixture)
        self.assertFalse(fixture.active)

    async def test_late_ipc_error_cannot_answer_next_query(self):
        network = local.LocalNetwork(0)
        address = ("127.2.0.2", 21001)
        first, second = asyncio.StreamReader(), asyncio.StreamReader()
        writer = Mock(drain=AsyncMock())
        network.ipc[1] = address, (first, writer)
        replacement = second, Mock(drain=AsyncMock())
        with patch.object(asyncio, "open_connection", AsyncMock(return_value=replacement)):
            with self.assertRaises(asyncio.TimeoutError):
                await network.request(1, "get", {"key": "first"}, 0.001)
            writer.close.assert_called_once()
            first.feed_data(MISSING)
            second.feed_data(VALUE[:-1] + b"2")
            result = await network.request(1, "get", {"key": "second"}, 1)
            self.assertEqual(result, (0, {"value": "v"}))
            await network.close()

    async def test_bad_results_stay_in_denominator(self):
        class MixedReplies:
            def check(self):
                pass

            async def request(self, index, method, args, timeout):
                key = args["key"]
                if key == "timeout":
                    raise asyncio.TimeoutError()
                if key == "missing":
                    return 11, {}
                return 0, {"value": "incorrect" if key == "mismatch" else "expected"}

        keys = ["hit", "timeout", "missing", "mismatch", "late"]
        data = [(key, "expected", 1, 2, 3) for key in keys]
        log = io.StringIO()
        with patch.object(bench, "time") as clock:
            clock.monotonic.side_effect = [0, 1, 1, 131, 131, 132, 132, 133, 133, 139]
            result = await bench.phase("online", MixedReplies(), data, log)
        self.assertEqual(result["hits"], 2)
        self.assertEqual(result["hits_5s"], 1)
        self.assertEqual(result["rate"], 2 / 5)
        self.assertEqual(result["rate_5s"], 1 / 5)
        self.assertEqual(result["mismatch"], 1)
        self.assertEqual(result["timeouts"], 1)
        rows = [json.loads(line) for line in log.getvalue().splitlines()]
        self.assertEqual([row["hit"] for row in rows], [True, False, False, False, True])
        # Count only successful write replies strictly before the IPC cutoff.
        with patch.object(bench, "time") as clock:
            clock.monotonic.side_effect = [0, 1, 1, 131, 131, 132, 132, 137, 137, 143]
            result = await bench.phase("put", MixedReplies(), data, io.StringIO())
        self.assertEqual(result["ok"], 3)
        self.assertEqual(result["ok_5s"], 1)
        self.assertEqual(result["rate_5s"], 1 / 5)


# Hand-encoded examples from proto/message.proto, independent of wire.py.
GET_STATUS = b'\x0a\x1c\x0a\x031.0\x12\x03get\x1a\x0d\x0a\x03key\x12\x06status\x22\x011'
# A map entry {"value": "v"}, followed by a NodeInfo and tid "1".
VALUE = b'\x12\x1c\x0a\x031.0\x12\x12\x0a\x0a\x0a\x05value\x12\x01v\x12\x04\x0a\x02qp\x1a\x011'
MISSING = b'\x1a\x02\x08\x0b'


class WireTest(unittest.IsolatedAsyncioTestCase):
    async def test_fragments_and_next_message(self):
        self.assertEqual(wire.query("get", {"key": "status"}, "1"), GET_STATUS)
        stream = asyncio.StreamReader()
        stream.feed_data(VALUE[:1])
        asyncio.get_running_loop().call_soon(stream.feed_data, VALUE[1:] + MISSING)
        self.assertEqual(await wire.response(stream, "1"), (0, {"value": "v"}))
        self.assertEqual((await wire.response(stream, "2"))[0], 11)

    async def test_truncated_frame(self):
        stream = asyncio.StreamReader()
        stream.feed_data(VALUE[:-1])
        stream.feed_eof()
        with self.assertRaises(asyncio.IncompleteReadError):
            await wire.response(stream, "1")

    async def test_wrong_tid(self):
        stream = asyncio.StreamReader()
        stream.feed_data(VALUE)
        stream.feed_eof()
        with self.assertRaises((ValueError, RuntimeError)):
            await wire.response(stream, "2")


if __name__ == "__main__":
    unittest.main(verbosity=2)
