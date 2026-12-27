import collections, glob, json, os, re, sys
out = sys.argv[1]
data = collections.defaultdict(list)
for f in sorted(glob.glob(out + '/*.log')):
    m = re.match(r'(base|new)-delay(\d+)-r(\d)-(measure|register)\.log', os.path.basename(f))
    if not m: continue
    for line in open(f, errors='replace'):
        if line.startswith('BENCH step '):
            s = json.loads(line[11:])
            data[(int(m[2]), s['name'], m[1])].append(s)
names = ['idle', 'create wallet', 'register', 'login', 'seller page', 'messages page', 'inventory page', 'orders page',
         'publish listing', 'send message', 'change stock', 'rate seller', 'place order']
def cell(runs):
    if not runs: return 'not run'
    stalls = sorted(r['stall_ms'] for r in runs)
    done = sorted(r['done_ms'] for r in runs if r['ok'])
    return '%d (%s) | %d/%d, %s' % (stalls[len(stalls) // 2], '/'.join(map(str, stalls)), len(done), len(runs), done[len(done) // 2] if done else '-')
for delay in (0, 100):
    print(f'\n### loopback delay {delay} ms each way\n')
    print('| step | gui-base worst stall ms, median (all runs) | done runs, ms | merged worst stall ms | done runs, ms |')
    print('|---|---|---|---|---|')
    for n in names:
        print(f"| {n} | {cell(data.get((delay, n, 'base')))} | {cell(data.get((delay, n, 'new')))} |")
