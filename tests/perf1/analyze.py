#!/usr/bin/env python3
"""analyze.py perf.data OUT_PREFIX APP_DIR: per process of neroshop/neroshopd where the samples are.
Writes PREFIX.txt (self, inclusive, inclusive by source line of neroshop's own code) and PREFIX-<name>.folded/.svg."""
import collections, pathlib, re, subprocess as sp, sys
data, prefix, app = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
FREQ_NOTE = 'samples; at the recording frequency one sample is 1/F s of one core'
p = sp.Popen(['perf', 'script', '-i', data, '--no-inline', '-F', 'comm,pid,tid,ip,sym,dso'], stdout=sp.PIPE, stderr=sp.DEVNULL, text=True, errors='replace')
samples = collections.defaultdict(list) # pid -> [(thread comm, tid, [(ip, sym, dso)] leaf first)]
head, stack = None, []
def flush():
    if head and stack: samples[head[1]].append((head[0], head[2], tuple(stack)))
for line in p.stdout:
    if line.startswith('\t'):
        m = re.match(r'\s*([0-9a-f]+) (.*) \((.*)\)\s*$', line)
        if m: stack.append((int(m[1], 16), m[2], m[3]))
    elif line.strip():
        flush(); stack = []
        m = re.match(r'(.*?)\s+(\d+)/(\d+)\s*$', line.rstrip())
        head = (m[1].strip(), int(m[2]), int(m[3])) if m else None
flush(); p.wait()
def program(pid):
    dsos = collections.Counter(f[2].rsplit('/', 1)[-1] for s in samples[pid] for f in s[2])
    for name in ('neroshopd', 'neroshop'):
        if dsos[name]: return name
out = []
for pid in sorted(samples, key=lambda q: -len(samples[q])):
    name = program(pid)
    if not name or len(samples[pid]) < 3: continue
    ss = samples[pid]; total = len(ss)
    # source lines of our own binary (linked without PIE, so ip is the address in the file)
    addrs = sorted({ip - (1 if i else 0) for _, _, st in ss for i, (ip, _, dso) in enumerate(st) if dso.rsplit('/', 1)[-1] == name})
    lines = {}
    if addrs:
        r = sp.run(['addr2line', '-e', str(app / name), '-f', '-C', '-i', '-a'], input=''.join(f'{a:x}\n' for a in addrs), capture_output=True, text=True)
        cur, pend = None, []
        def done():
            if cur is not None: lines[cur] = [(pend[i], pend[i + 1]) for i in range(0, len(pend) - 1, 2)]
        for l in r.stdout.splitlines():
            if l.startswith('0x'): done(); cur, pend = int(l, 16), []
            else: pend.append(l)
        done()
    def short(s): return re.sub(r'\(.*', '', s)[:110] if len(s) > 60 else s[:110]
    self_c, incl_c, src_self, src_incl, thr = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    folded = collections.Counter()
    for tname, tid, st in ss:
        thr[f'{tname} {tid}'] += 1
        self_c[(short(st[0][1]), st[0][2].rsplit('/', 1)[-1])] += 1
        seen, sseen, first_own = set(), set(), None
        for i, (ip, sym, dso) in enumerate(st):
            d = dso.rsplit('/', 1)[-1]
            key = (short(sym), d)
            if key not in seen: seen.add(key); incl_c[key] += 1
            if d == name:
                for fn, loc in lines.get(ip - (1 if i else 0), []):
                    m = re.search(r'/((?:src|qml)/[^:]+):(\d+)', loc)
                    if not m or '/external/' in loc: continue
                    k = f'{m[1]}:{m[2]}  {short(fn)}'
                    if first_own is None: first_own = k
                    if k not in sseen: sseen.add(k); src_incl[k] += 1
        if first_own: src_self[first_own] += 1
        folded[';'.join([tname] + [short(f[1]).replace(';', ':') if f[1] != '[unknown]' else f'[{f[2].rsplit("/", 1)[-1]}]' for f in reversed(st)])] += 1
    out.append(f'##### {name} pid {pid}: {total} samples')
    def table(title, c, n, f=lambda k: str(k)):
        out.append(f'--- {title}')
        for k, v in c.most_common(n): out.append(f'{100 * v / total:5.1f}% {v:7}  {f(k)}')
    table('threads', thr, 12)
    table('self', self_c, 30, lambda k: f'{k[0]}  [{k[1]}]')
    table('inclusive', incl_c, 70, lambda k: f'{k[0]}  [{k[1]}]')
    table('nearest own source line below the leaf', src_self, 30)
    table('inclusive by own source line', src_incl, 70)
    fold = pathlib.Path(f'{prefix}-{name}.folded')
    fold.write_text(''.join(f'{k} {v}\n' for k, v in folded.items()))
    with open(f'{prefix}-{name}.svg', 'w') as svg:
        sp.run(['perl', '/opt/FlameGraph/flamegraph.pl', '--title', f'{pathlib.Path(prefix).name} {name}', '--minwidth', '0.3', str(fold)], stdout=svg)
    fold.unlink()
pathlib.Path(prefix + '.txt').write_text('\n'.join(out) + '\n')
