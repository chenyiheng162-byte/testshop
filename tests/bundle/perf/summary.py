"""summary.py RUNS OUT: puts the repetitions of perf.py together (one result.json per machine): median, minimum and maximum
for main and for this branch. A value that was never reached counts as missing and is shown as n of m."""
import json, pathlib, statistics, sys
runs, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); out.mkdir(exist_ok=True)
rows, order, bad = {}, [], []
def put(scene, what, kind, v):
    k = (scene, what)
    if k not in rows: rows[k] = {'base': [], 'new': []}; order.append(k)
    rows[k][kind].append(v)
def ms(v): return None if v is None or v is False or v < 0 else v
for f in sorted(runs.glob('perf-*/result.json')):
    d = json.loads(f.read_text()); name = f.parent.name; app = ' with the price branch' if 'with-price' in name else ''; scene = f'{d["mode"]} {d["n"]}{app}'
    bad += [f'{name}: {e[:200]}' for e in d['errors']]
    for r in d['runs']:
        k = r['kind']
        if d['mode'] in ('ui', 'slow'):
            for a, v in r['startup'].items(): put(scene, 'start: ' + a, k, ms(v))
            for a, v in r['actions'].items():
                if 'conds' not in v:
                    for x in ('median_ms', 'p95_ms', 'max_ms'): put(scene, f'{a}: frame {x}', k, v[x])
                    continue
                put(scene, a + ': done', k, max(v['conds'].values(), default=v['first_frame_ms']) if v['all_met'] else None)
                put(scene, a + ': longest freeze', k, v['stall_max_ms'])
        elif d['mode'] in ('offline', 'late'):
            part = f'{r["offline"]} sellers offline' if 'offline' in r else f'peers after {r["peers_after_s"]} s'
            for c, v in r['conds'].items(): put(f'{scene}, {part}', 'home ' + c, k, ms(v))
            put(f'{scene}, {part}', 'longest freeze', k, r['stall'])
            if 'search' in r: put(f'{scene}, {part}', 'search meanwhile', k, ms(r['search']['1img']))
        else:
            for a, v in r.items():
                if a in ('kind', 'rep'): continue
                if isinstance(v, dict):
                    for b, w in v.items(): put(scene, f'{a} {b}', k, ms(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else w)
                else: put(scene, a, k, v)
def show(v):
    if not v: return '-'
    if all(isinstance(x, (int, float)) and not isinstance(x, bool) or x is None for x in v):
        have = sorted(x for x in v if x is not None)
        if not have: return f'never (0 of {len(v)})'
        return f'{statistics.median(have):.0f} ({have[0]:.0f}-{have[-1]:.0f})' + ('' if len(have) == len(v) else f', {len(have)} of {len(v)}')
    return ' / '.join(sorted({json.dumps(x) for x in v}))
text = ['| scene | what (ms) | main | this branch | runs |', '|---|---|---|---|---|'] + [f'| {s} | {w} | {show(rows[s, w]["base"])} | {show(rows[s, w]["new"])} | {len(rows[s, w]["base"])}+{len(rows[s, w]["new"])} |' for s, w in sorted(order, key=lambda k: (k[0], order.index(k)))]
if bad: text += ['', 'Errors:'] + ['- ' + b for b in bad]
(out / 'summary.md').write_text('\n'.join(text) + '\n'); (out / 'summary.json').write_text(json.dumps([{'scene': s, 'what': w, **rows[s, w]} for s, w in order], indent=1)); print('\n'.join(text))
