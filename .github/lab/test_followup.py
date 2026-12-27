"""No daemons or sockets. The fake outage discards all non-author copies."""
import asyncio
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import bench
import local
from selftest import FakeDaemons, KEYS, NODES


class ReplayFixture(FakeDaemons):
    def __init__(self, republish):
        super().__init__()
        self.homes = {}
        self.republish = republish
        self.restarted = False

    async def listen(self, handler, ip, port):
        if self.hosts and not self.active:
            self.restarted = True
            self.subnet += 8
            self.hosts.clear()
            self.listeners.clear()
            self.reads['half'].clear()
            if not self.republish:
                for key in self.records:
                    self.records[key] = self.records[key][0], {self.writers[key]}
        return await super().listen(handler, ip, port)

    def request(self, index, method, args):
        if method == "get" and args.get("local") == "1":
            value, peers = self.records[args['key']]
            return {"value": value} if index in peers else None
        return super().request(index, method, args)

    def launch(self, *args, **kwargs):
        index = len(self.hosts)
        if self.restarted:
            assert kwargs['cwd'] == self.homes[index]
        else:
            self.homes[index] = kwargs['cwd']
        return super().launch(*args, **kwargs)


class FollowupTest(unittest.IsolatedAsyncioTestCase):
    async def test_records_qualify_for_order_replay(self):
        records = [row[1] for row in bench.plan(80, 300, 417)[1]]
        records.append(bench.probe_order('background')[1])
        for raw in records:
            item = json.loads(raw)
            self.assertEqual(item['metadata'], 'order')
            self.assertTrue(item['id'])
            self.assertTrue(item['items'])
            self.assertTrue(all(i['seller_id'] for i in item['items']))

    async def test_restart_and_same_half(self):
        for republish in (False, True):
            fixture = ReplayFixture(republish)
            with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp, \
                    patch.object(local.subprocess, "Popen", fixture.launch), \
                    patch.object(asyncio, "start_server", fixture.listen), \
                    patch.object(asyncio, "open_connection", fixture.connect), \
                    patch.object(asyncio, "sleep", AsyncMock()) as wait:
                root = Path(tmp)
                result = await bench.run_case('test', root / 'build/neroshopd', root / 'run',
                                              NODES, KEYS, 7331, local.LocalNetwork(0), restart=45)
                wait.assert_any_await(45)
                self.assertFalse(fixture.active)
                self.assertEqual(fixture.killed, set(result['offline']))
                self.assertTrue((root / 'run/node-000/restart.log').exists())
                self.assertEqual(len((root / 'run/requests.jsonl').read_text().splitlines()), KEYS * 4)
                hits = sum(not nodes.isdisjoint(set(fixture.hosts) - fixture.killed)
                           for _, nodes in fixture.records.values())
                self.assertEqual(result['restart_half']['hits'], hits)
                self.assertEqual(result['half']['hits'] == hits, republish)
                self.assertEqual(len(result['restart_sample']), 5)
                for row in result['restart_sample']:
                    self.assertIn(row['writer'], row['holders'])
                    self.assertEqual(len(row['holders']), 4 if republish else 1)

    async def test_latency_includes_failures(self):
        replies = Mock(request=AsyncMock(side_effect=[(0, {}), (9, {}), asyncio.TimeoutError()]))
        data = [(str(i), 'value', 1, 2, 3) for i in range(3)]
        with patch.object(bench, 'time') as clock:
            clock.monotonic.side_effect = [0, 1, 1, 6, 6, 136]
            result = await bench.phase('put', replies, data, io.StringIO())
        self.assertEqual((1, 5, 130), (result['ok_5s'], result['p50_s'], result['p95_s']))

    async def test_followup_observes_new_remote_copies_and_shutdown(self):
        network = Mock(reconnect=AsyncMock(), ipc=dict.fromkeys(range(1, 9)))
        held = set()

        async def exit_writer(index, interrupt):
            network.ipc.pop(index)
            return 0.25

        async def request(index, method, args, timeout):
            if method == 'put':
                self.assertEqual(timeout, 5)
                self.assertEqual(json.loads(args['value'])['metadata'], 'order')
                return 0, {}
            self.assertEqual((method, args['local']), ('get', '1'))
            label = 'background' if args['key'] == bench.probe_order('background')[0] else 'disconnect'
            return (0, {'value': bench.probe_order(label)[1]}) if index in held else (11, {})

        async def pause(_):
            held.update([5, 6, 7])

        held.update([1, 2, 3, 4])
        network.request = request
        network.exit_writer = exit_writer
        with patch.object(asyncio, 'sleep', pause):
            result = await bench.probe(network, 8)
        network.reconnect.assert_awaited_once_with(1)
        self.assertEqual(result['background']['added'], [5, 6, 7])
        self.assertEqual(result['shutdown']['exit_s'], 0.25)
        self.assertEqual(result['disconnect']['exit_s'], 0.25)
        self.assertEqual(result['disconnect']['after_exit'], [1, 4, 5, 6, 7])

    async def test_probe_rejects_incomplete_put(self):
        network = Mock(request=AsyncMock(return_value=(9, {})))
        with self.assertRaisesRegex(RuntimeError, 'IPC success'):
            await bench.probe(network, 80)

    async def test_probe_with_distinct_global_contacts(self):
        import hashlib
        target = int(bench.probe_order('background')[0], 16)
        def distance(i):
            return int(hashlib.sha3_256(bench.hostname(i).encode()).hexdigest(), 16) ^ target
        self.assertEqual(sorted(range(2, 81), key=distance)[:3], [50, 75, 59])

    async def test_restart_preloads_seed_contacts(self):
        network = local.LocalNetwork(2)
        network.routes[bench.hostname(12), 22012] = ('127.2.2.13', 22012)
        new = network.restart()
        self.assertEqual(new.routes[bench.hostname(12), 22012], ('127.2.10.13', 22012))
        self.assertFalse(new.processes)

    async def test_exit_does_not_block_loop(self):
        network = local.LocalNetwork(0)
        process = Mock(returncode=0)
        process.poll.side_effect = [None, None, 0]
        writer = Mock()
        network.processes[1] = process
        network.ipc[1] = (None, (None, writer))
        with patch.object(asyncio, 'sleep', AsyncMock()) as wait:
            await network.exit_writer(1, interrupt=True)
        process.send_signal.assert_called_once()
        wait.assert_awaited()
        writer.close.assert_called_once()
        self.assertNotIn(1, network.processes)


if __name__ == '__main__':
    unittest.main(verbosity=2)
