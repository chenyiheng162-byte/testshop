"""Fixed order workload, run independently with each daemon build."""
import argparse
import asyncio
import base64
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import time


def hostname(index):
    # 56-character synthetic names. The seed name also appears in prepare.py.
    label = base64.b32encode(index.to_bytes(35, 'big')).decode().lower()
    return label + '.onion'


def ports(index):
    return 21000 + index, 22000 + index, 23000 + index  # IPC, DHT, SOCKS


def order(identifier):
    value = json.dumps({'metadata': 'order', 'id': identifier, 'items': [{'seller_id': 'shop'}]},
                       sort_keys=True, separators=(',', ':'))
    return hashlib.sha3_256(value.encode()).hexdigest(), value


def plan(nodes, keys, seed):
    rng = random.Random(seed)
    members = list(range(1, nodes + 1))
    offline = sorted(rng.sample(members, nodes // 2))
    live = sorted(set(members) - set(offline))
    data = []
    for i in range(keys):
        key, value = order(f'lab-{seed}-{i}')
        author, first = rng.sample(members, 2)
        second = rng.choice([p for p in live if p not in (author, first)])
        data.append((key, value, author, first, second))
    return offline, data


async def joined(network, nodes):
    deadline = time.monotonic() + 120
    waiting = set(range(1, nodes + 1))
    peers = {}
    while waiting:
        network.check()
        for i in list(waiting):
            code, status = await network.request(i, 'get', {'key': 'status'}, 5)
            if code or status['host'] != hostname(i) or int(status['port']) != ports(i)[1]:
                raise RuntimeError(f'wrong daemon identity for node {i}: {status}')
            peers[i] = int(status['connected_peers'])
            if peers[i] >= 3:
                waiting.remove(i)
        if waiting:
            if time.monotonic() >= deadline:
                raise RuntimeError(f'fewer than three peers after join for {sorted(waiting)}')
            await asyncio.sleep(0.25)
    return peers


async def phase(label, network, data, log):
    # One outstanding request per ordinary node. Keep the same request plan
    # when a previous write fails, so every key stays in the denominator.
    grouped = defaultdict(list)
    column = {'put': 2, 'online': 3, 'half': 4, 'restart_half': 4}[label]
    for row in data:
        grouped[row[column]].append(row[:2])
    codes = Counter()
    counts = Counter()
    durations = []
    method = 'put' if label == 'put' else 'get'

    async def worker(index, records):
        for key, value in records:
            network.check()
            args = {'key': key}
            if method == 'put':
                args['value'] = value
            start = time.monotonic()
            try:
                code, result = await network.request(index, method, args, 130)
            except asyncio.TimeoutError:
                code, result = 'timeout', {}
            elapsed = time.monotonic() - start
            durations.append(elapsed)
            codes[str(code)] += 1
            hit = code == 0 and result.get('value') == value
            if method == 'put':
                counts['ok_5s'] += code == 0 and elapsed < 5
            else:
                counts['hits'] += hit
                counts['hits_5s'] += hit and elapsed < 5
                counts['mismatch'] += code == 0 and not hit
            log.write(json.dumps(dict(phase=label, node=index, key=key, code=code,
                                      elapsed_s=round(elapsed, 6), hit=hit if method == 'get' else None)) + '\n')

    jobs = [asyncio.create_task(worker(i, rows)) for i, rows in grouped.items()]
    try:
        await asyncio.gather(*jobs)
    finally:
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
    log.flush()
    network.check()
    durations.sort()
    stats = dict(ok=codes['0'], codes=dict(codes), timeouts=codes['timeout'],
                 p50_s=round(durations[math.ceil(len(data) * .50) - 1], 6),
                 p95_s=round(durations[math.ceil(len(data) * .95) - 1], 6))
    if method == 'put':
        stats.update(counts, rate_5s=counts['ok_5s'] / len(data))
    else:
        stats.update(counts, rate=counts['hits'] / len(data), rate_5s=counts['hits_5s'] / len(data))
    return stats


def probe_order(label):
    # Chosen on a sequential join graph so the first three contacts and
    # global nearest three differ. Concurrent joins can give another view.
    suffix = {'background': 117, 'shutdown': 45, 'disconnect': 20}[label]
    return order(f'probe-{label}-{suffix}')


async def holders(network, key, value):
    members = list(network.ipc)
    replies = await asyncio.gather(*(network.request(i, 'get', {'key': key, 'local': '1'}, 5)
                                     for i in members))
    if any(code != 11 and (code or fields.get('value') != value) for code, fields in replies):
        raise RuntimeError('unexpected local-only reply')
    return sorted(i for i, (code, _) in zip(members, replies) if code == 0)


async def probe(network, nodes):
    # The archive delays FIND_NODE only for these synthetic keys. Observe
    # actual RAM/cache contents via the daemon's existing local-only IPC GET.
    async def write(index, label):
        key, value = probe_order(label)
        start = time.monotonic()
        code, _ = await network.request(index, 'put', {'key': key, 'value': value}, 5)
        elapsed = time.monotonic() - start
        if code or elapsed >= 5:
            raise RuntimeError(f'{label}: expected IPC success before 5s, got {code} in {elapsed}s')
        return dict(key=key, writer=index, elapsed_s=round(elapsed, 6))

    record = await write(1, 'background')
    await network.reconnect(1)
    key, value = probe_order('background')
    record['initial'] = await holders(network, key, value)
    await asyncio.sleep(32)
    record['later'] = await holders(network, key, value)
    record['added'] = sorted(set(record['later']) - set(record['initial']))
    def distance(index):
        return int(hashlib.sha3_256(hostname(index).encode()).hexdigest(), 16) ^ int(key, 16)
    record['global_nearest'] = sorted(range(2, nodes + 1), key=distance)[:3]
    if len(set(record['initial']) - {1}) < 3 or not set(record['initial']) <= set(record['later']):
        raise RuntimeError(f'inconsistent storage after IPC success: {record}')

    shutdown, disconnect = await asyncio.gather(write(2, 'shutdown'), write(3, 'disconnect'))
    disconnect['initial'] = await holders(network, *probe_order('disconnect'))
    network.check()
    shutdown['exit_s'], disconnect['exit_s'] = await asyncio.gather(
        network.exit_writer(2, interrupt=True), network.exit_writer(3, interrupt=False))
    network.check()
    disconnect['after_exit'] = await holders(network, *probe_order('disconnect'))
    disconnect['added'] = sorted(set(disconnect['after_exit']) - set(disconnect['initial']))
    if not disconnect['after_exit']:
        raise RuntimeError('no surviving remote copy after the last IPC client disconnected')
    return dict(background=record, shutdown=shutdown, disconnect=disconnect)


OTHER = None  # --mixed: even nodes and the seed run main


async def launch(network, binary, root, nodes, restart=False):
    for index in range(nodes + 1):
        home = root / f'node-{index:03}'
        host = hostname(index)
        if not restart:
            location = home / '.config/neroshop/tor/hidden_service_1'
            location.mkdir(parents=True)
            (location / 'hostname').write_text(host + '\n')
        await network.start(index, OTHER if OTHER and index % 2 == 0 else binary, home, host, *ports(index))
    return await joined(network, nodes)


async def run_case(name, binary, root, nodes, keys, seed, network, settle=0,
                   restart=None, probe_only=False):
    root.mkdir(parents=True, exist_ok=True)
    report = dict(name=name, nodes=nodes, settle_s=settle)
    revision = binary.parent.parent / 'LAB_REVISION'
    if revision.is_file():
        report['revision'] = revision.read_text().strip()
    try:
        report['peers_at_check'] = await launch(network, binary, root, nodes)
        if settle:
            await asyncio.sleep(settle)
            report['peers_at_check'] = await joined(network, nodes)
        if probe_only:
            report['probe'] = await probe(network, nodes)
            print(name, 'probe', json.dumps(report['probe']), flush=True)
        else:
            offline, data = plan(nodes, keys, seed)
            report.update(keys=keys, seed=seed, offline=offline)
            with (root / 'requests.jsonl').open('x') as log:
                labels = ['put', 'online', 'half']
                if restart is not None:
                    labels.append('restart_half')
                for label in labels:
                    if label == 'online' and settle:
                        await asyncio.sleep(settle)
                    if label == 'restart_half':
                        await network.close()
                        network = network.restart()
                        report['peers_at_restart'] = await launch(network, binary, root, nodes, True)
                        report['restart_wait_s'] = restart
                        await asyncio.sleep(restart)
                        network.check()
                        report['restart_sample'] = [
                            dict(key=key, writer=i, holders=await holders(network, key, value))
                            for key, value, i, *_ in data[:5]]
                    if label in ('half', 'restart_half'):
                        for index in offline:
                            await network.kill(index)
                    report[label] = await phase(label, network, data, log)
                    print(name, label, json.dumps(report[label]), flush=True)
        (root / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
        return report
    finally:
        await network.close()


async def main(args):
    from local import LocalNetwork, require_isolation
    require_isolation()
    args.output.mkdir(parents=True)
    results = []
    if args.mixed:
        global OTHER
        OTHER = args.main.resolve(strict=True)
    for name in ('lookup',) if args.mixed else ('main', 'lookup', 'republish'):
        if getattr(args, name) is None:
            continue
        binary = getattr(args, name).resolve(strict=True)
        results.append(await run_case(name, binary, args.output / name, args.nodes,
                                      args.keys, args.seed, LocalNetwork(len(results)), settle=args.settle,
                                      restart=args.restart, probe_only=args.probe))
    (args.output / 'summary.json').write_text(json.dumps(results, indent=2) + '\n')
    if not args.probe and any(r['put']['ok'] == 0 for r in results):
        raise RuntimeError('no successful writes in a run, check daemon logs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--main', required=True, type=Path)
    parser.add_argument('--lookup', required=True, type=Path)
    parser.add_argument('--republish', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--restart', type=int, metavar='SECONDS', help='wait after restarting all nodes, then drop the same half')
    mode.add_argument('--probe', action='store_true', help='run the IPC and shutdown probes only')
    parser.add_argument('--mixed', action='store_true')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--nodes', type=int, default=80, help='ordinary nodes, plus one seed')
    parser.add_argument('--keys', type=int, default=300)
    parser.add_argument('--seed', type=int, default=417)
    parser.add_argument('--settle', type=int, default=5, help='seconds to wait after joining and writing')
    options = parser.parse_args()
    if options.nodes not in range(60, 100, 2) or options.keys < 200 or options.settle < 0:
        parser.error('choose an even node count (60..98), at least 200 keys and a nonnegative wait')
    if options.restart is not None and options.restart < 0:
        parser.error('choose a nonnegative restart wait')
    asyncio.run(main(options))
