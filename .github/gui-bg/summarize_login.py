"""Summarize one-login.sh logs. Usage: python3 summarize_login.py OUT"""
import json
import math
from pathlib import Path
import re
import sys


def key_ms(window):
    # Count overlapping calls just once when subtracting wall time.
    events = re.findall(r'BENCH rsa bits=(\d+) start_ns=(\d+) end_ns=(\d+) ok=(-?\d+)', window)
    if len(events) != window.count('BENCH rsa '):
        raise ValueError('malformed RSA timing')
    if not any(bits == '4096' for bits, *_ in events):
        raise ValueError('no RSA-4096 sample; check LD_PRELOAD and shared libcrypto')
    spans = []
    for _, start, end, ok in events:
        if ok != '1' or int(end) <= int(start):
            raise ValueError('failed RSA call or invalid timing')
        spans.append((int(start), int(end)))
    elapsed = last = 0
    for start, end in sorted(spans):
        elapsed += max(0, end - max(start, last))
        last = max(last, end)
    return elapsed / 1_000_000


def sample(path, case):
    log = path.read_text(errors='replace')
    if re.findall(r'BENCH exit (\d+)', log) != ['0']:
        raise ValueError('missing clean exit, GUI failed or timed out')
    if log.count('BENCH login start') != 1 or log.count('BENCH login {') != 1:
        raise ValueError('missing or duplicate login markers')
    window, _, payload = log.split('BENCH login start')[1].partition('BENCH login ')
    data, _ = json.JSONDecoder().raw_decode(payload)
    total = data['total_ms']
    if data['ok'] is not True or type(total) is not int or total <= 0:
        raise ValueError('login failed or invalid timing')
    rsa = key_ms(window)
    if rsa > total + 1:  # Bench.now() has millisecond resolution
        raise ValueError('RSA exceeds login duration')
    active = 0
    if case == 'catalog':
        started, active = data['catalog_started'], data['catalog_active']
        if type(started) is not int or started < 5 or type(active) is not int or active < 0:
            raise ValueError('invalid catalog workload')
    return total, rsa, max(0, total - rsa), active


def report(out):
    complete = True
    print('### Login, 100 ms each way (ms, nearest-rank P50 / P95)\n')
    print('| case | build | valid | total P50 | P95 | RSA P50 | P95 | total − RSA P50 | P95 | ≥5 active misses at start |')
    print('|---|---|---|---|---|---|---|---|---|---|')
    for case, expected in [('cart', 30), ('catalog', 10)]:
        for build in ('base', 'old', 'new'):
            runs = []
            for i in range(1, expected + 1):
                path = out / f'{build}-{case}-r{i}.log'
                try:
                    runs.append(sample(path, case))
                except (OSError, ValueError, KeyError, TypeError) as error:
                    complete = False
                    print(f'{path.name}: {error}', file=sys.stderr)
            n = len(runs)
            cells = []
            for metric in range(3):
                values = sorted(r[metric] for r in runs)
                for p in (0.50, 0.95):
                    cells.append(f'{values[math.ceil(n*p)-1]:.1f}' if n else '—')
            active = sum(r[3] >= 5 for r in runs) if case == 'catalog' else '—'
            print(f'| {case} | {build} | {n}/{expected} | {" | ".join(cells)} | {active} |')
    print('\nSubtract RSA per login before ranking. Only valid samples are shown.')
    if not complete:
        print('\n**Incomplete run.** See stderr for missing, failed or uninstrumented logins.')
    return complete


if __name__ == '__main__':
    sys.exit(0 if report(Path(sys.argv[1])) else 1)
