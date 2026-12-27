"""Fixed order workload, run independently with each daemon build."""
import argparse
import asyncio
import base64
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import time


def hostname(index):
    # 56-character synthetic names. The seed name also appears in prepare.py.
    label = base64.b32encode(index.to_bytes(35, 'big')).decode().lower()
    return label + '.onion'


def ports(index):
    return 21000 + index, 22000 + index, 23000 + index  # IPC, DHT, SOCKS


def plan(nodes, keys, seed):
    rng = random.Random(seed)
    members = list(range(1, nodes + 1))
    offline = sorted(rng.sample(members, nodes // 2))
    live = sorted(set(members) - set(offline))
    data = []
    for i in range(keys):
        value = json.dumps({'metadata': 'order', 'id': f'lab-{seed}-{i}', 'items': []},
                           sort_keys=True, separators=(',', ':'))
        key = hashlib.sha3_256(value.encode()).hexdigest()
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
    column = {'put': 2, 'online': 3, 'half': 4}[label]
    for row in data:
        grouped[row[column]].append(row[:2])
    codes = Counter()
    counts = Counter()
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
    stats = dict(ok=codes['0'], codes=dict(codes), timeouts=codes['timeout'])
    if method == 'put':
        stats.update(counts, rate_5s=counts['ok_5s'] / len(data))
    else:
        stats.update(counts, rate=counts['hits'] / len(data), rate_5s=counts['hits_5s'] / len(data))
    return stats


async def run_case(name, binary, root, nodes, keys, seed, network, settle=0, other=None):
    root.mkdir(parents=True, exist_ok=True)
    offline, data = plan(nodes, keys, seed)
    report = dict(name=name, nodes=nodes, keys=keys, seed=seed, offline=offline, settle_s=settle)
    revision = binary.parent.parent / 'LAB_REVISION'
    if revision.is_file():
        report['revision'] = revision.read_text().strip()
    try:
        for index in range(nodes + 1):
            home = root / f'node-{index:03}'
            location = home / '.config/neroshop/tor/hidden_service_1'
            location.mkdir(parents=True)
            host = hostname(index)
            (location / 'hostname').write_text(host + '\n')
            await network.start(index, binary if other is None or index % 2 else other, home, host, *ports(index))
        report['peers_at_check'] = await joined(network, nodes)
        if settle:
            await asyncio.sleep(settle)
            report['peers_at_check'] = await joined(network, nodes)
        with (root / 'requests.jsonl').open('x') as log:
            for label in ('put', 'online', 'half'):
                if label == 'online' and settle:
                    await asyncio.sleep(settle)  # Let the ordinary announcement thread run.
                if label == 'half':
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
    for name in args.cases.split(','):
        # mixed: even nodes and the seed run main, odd ones the new version
        binary = getattr(args, 'lookup' if name == 'mixed' else name).resolve(strict=True)
        other = args.main.resolve(strict=True) if name == 'mixed' else None
        results.append(await run_case(name, binary, args.output / name, args.nodes,
                                      args.keys, args.seed, LocalNetwork(len(results)), settle=args.settle, other=other))
    (args.output / 'summary.json').write_text(json.dumps(results, indent=2) + '\n')
    if any(r['put']['ok'] == 0 for r in results):
        raise RuntimeError('no successful writes in a run, check daemon logs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--main', required=True, type=Path)
    parser.add_argument('--lookup', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--nodes', type=int, default=80, help='ordinary nodes, plus one seed')
    parser.add_argument('--keys', type=int, default=300)
    parser.add_argument('--seed', type=int, default=417)
    parser.add_argument('--settle', type=int, default=5, help='seconds to wait after joining and writing')
    parser.add_argument('--cases', default='main,lookup')
    options = parser.parse_args()
    if options.nodes not in range(60, 100, 2) or options.keys < 200 or options.settle < 0:
        parser.error('choose an even node count (60..98), at least 200 keys and a nonnegative wait')
    asyncio.run(main(options))
