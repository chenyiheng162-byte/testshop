"""Does a buyer see the listings of a seller over the REAL Tor network?
The real neroshopd; seed, buyer and seller each have their own network namespace and their own Tor.
The only change to the programs: the built-in .onion seed address is replaced by the address of our own seed node,
so nothing talks to the public neroshop seed.

Usage: sudo python3 tor_lab.py NODE_BIN SEED_BIN OUT_DIR LIMIT
  A  the buyer is online first, then a seller that already has 1 listing comes online
  B  both online, the seller adds a second listing
  C  the seller is restarted (same onion address), the buyer asks for the listing again
     With FREEZE=seconds the seller is not restarted: its daemon is paused (SIGSTOP, Tor keeps running) for that long,
     the buyer asks once meanwhile, and again after the daemon resumes. Nothing is announced again.
"Seen" is the query of Backend::getListings() on the buyer's database, "get" is the IPC get the GUI sends for each hit."""
import datetime, hashlib, json, os, pathlib, pty, re, signal, sqlite3, subprocess as sp, sys, threading, time, traceback, uuid
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); import moneysig
PAUSE, CLIMIT = int(os.environ.get('PAUSE', '30')), int(os.environ.get('CLIMIT', '900'))
NODE, SEEDB, OUT, LIMIT = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve(), int(sys.argv[4])
ROOT = pathlib.Path('/tmp/nodes')
ONION = re.compile(rb'[a-z2-7]{56}\.onion'); ANSI = re.compile(r'\x1b\[[0-9;]*m')
FAKE_SEED = 'a' * 56 + '.onion'   # not a valid address: a session that cannot reach anybody
PIDS = {}; R = {}

def utc(t=None): return datetime.datetime.fromtimestamp(t or time.time(), datetime.timezone.utc).strftime('%H:%M:%S')
def say(*a): print(utc(), *a, flush=True)
def run(*c): return sp.run([str(x) for x in c], capture_output=True, text=True)

def until(f, sec, step=1.0):
    end = time.time() + sec
    while True:
        r = f()
        if r: return r
        if time.time() > end: return None
        time.sleep(step)

def netns(name):
    r = run('docker', 'run', '-d', '--name', name, '--network', 'bridge', 'alpine:3.20', 'sleep', '100000')
    assert r.returncode == 0, r.stderr
    PIDS[name] = run('docker', 'inspect', '-f', '{{.State.Pid}}', name).stdout.strip()

class Node:
    def __init__(s, name, binary, seed=None):
        s.name, s.binary, s.n, s.p, s.ipc, s.addr = name, binary, 0, None, None, None
        s.d = ROOT / name; (s.d / 'root').mkdir(parents=True); netns(name)
        s.cfg = s.d / 'root/.config/neroshop'; s.db = s.cfg / 'datastore/data.sqlite3'
        s.log = OUT / f'{name}.log'; s.log.touch(); s.mark = 0
        if seed: s.use(seed)
    def use(s, seed):
        b, n = ONION.subn(seed.encode(), s.binary.read_bytes()); assert n >= 1, 'no seed address in the binary'
        (s.d / 'neroshopd').write_bytes(b); (s.d / 'neroshopd').chmod(0o755)
    def ns(s, *c): return ['nsenter', '-t', PIDS[s.name], '-n', *[str(x) for x in c]]
    def make_onion(s):
        """lets Tor create the hidden service keys without connecting to anything"""
        hs = s.cfg / 'tor/hidden_service'; hs.parent.mkdir(parents=True)
        p = sp.Popen(['tor', '-f', '/nonexistent', '--ignore-missing-torrc', '--DisableNetwork', '1', '--SocksPort', '0',
                      '--DataDirectory', str(s.d / 'onion-tmp'), '--HiddenServiceDir', str(hs), '--HiddenServicePort', '50881 127.0.0.1:50881'],
                     stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        assert until(lambda: (hs / 'hostname').exists() and (hs / 'hostname').read_text().strip(), 60), 'no onion address'
        p.terminate(); p.wait(30)
        return (hs / 'hostname').read_text().strip()
    def start(s, ipc=True):
        s.n += 1; s.mark = s.log.stat().st_size; s.t = time.time()
        m, f = pty.openpty()   # a terminal, or stdout is buffered in 4 KB blocks
        s.p = sp.Popen(s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.d} /home && cd /home && exec ./neroshopd --network=tor'),
                       stdout=f, stderr=sp.STDOUT, start_new_session=True)
        os.close(f); threading.Thread(target=s.copy, args=(m,), daemon=True).start()
        say(s.name, f'start #{s.n}')
        a = until(lambda: re.search(r'Address: (\S+\.onion)', s.text()) or s.p.poll() is not None, 180)
        if not a or a is True: raise RuntimeError(f'TOR: {s.name} printed no onion address: {s.text()[-600:]}')
        s.addr = a.group(1)
        if ipc:
            s.ipc = sp.Popen(s.ns('python3', HERE / 'ipc.py'), stdin=sp.PIPE, stdout=sp.PIPE, text=True)
            line = s.ipc.stdout.readline(); assert 'ready' in line, f'{s.name}: no IPC'
    def copy(s, m):
        buf = b''
        with open(s.log, 'ab', buffering=0) as o:
            while True:
                try: b = os.read(m, 65536)
                except OSError: break
                if not b: break
                buf += b; *lines, buf = buf.split(b'\n')
                stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S.%f')[:10].encode()
                for l in lines:
                    l = re.sub(rb'[A-Za-z0-9~+/=-]{300,}', lambda x: x.group(0)[:12] + b'...', l.rstrip(b'\r'))
                    o.write(stamp + b' ' + l + b'\n')
        os.close(m)
    def text(s):
        """log of the current start"""
        with open(s.log, 'rb') as f:
            f.seek(s.mark); return ANSI.sub('', f.read().decode(errors='replace'))
    def alive(s):
        if s.p.poll() is not None: raise RuntimeError(f'CRASH: {s.name} exited with {s.p.returncode}: {s.text()[-600:]}')
        return True
    def tor_up(s): return 'Bootstrapped 100%' in s.text()
    def ask(s, **q):
        s.ipc.stdin.write(json.dumps(q) + '\n'); s.ipc.stdin.flush()
        return json.loads(s.ipc.stdout.readline() or '{"error":"daemon gone"}')
    def knows(s, o): return bool(o.addr) and f'{o.addr} added to routing table' in ANSI.sub('', s.log.read_text(errors='replace'))
    def stop(s):
        if not s.p: return
        t = time.time()
        if s.p.poll() is None:
            if s.ipc: s.ipc.kill(); s.ipc.wait()   # like closing the GUI: the daemon republishes and exits
            else: s.p.send_signal(signal.SIGINT)
            try: s.p.wait(60)
            except sp.TimeoutExpired: say(s.name, 'did not exit within 60 s, killed')
        try: os.killpg(s.p.pid, signal.SIGKILL)   # also a Tor that was left behind
        except ProcessLookupError: pass
        s.p.wait()
        if s.ipc: s.ipc.kill(); s.ipc.wait(); s.ipc = None
        say(s.name, f'stopped after {time.time() - t:.0f} s')
    def list(s, key, n):
        """Seller::list_item(): the same fields and key as Serializer::serialize()"""
        i = str(uuid.uuid4())
        v = {'id': i, 'seller_id': key.address, 'quantity': 3, 'price': 12.5, 'currency': 'USD', 'condition': 'New', 'location': 'Worldwide',
             'date': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'signature': key.sign(i),
             'payment_methods': ['Crypto'], 'payment_coins': ['Monero'], 'payment_options': ['Escrow'], 'delivery_options': ['Shipping'],
             'product': {'name': f'Lab listing {n}', 'description': 'A listing of the lab, only in a private test network', 'category': 'Miscellaneous'},
             'metadata': 'listing'}
        v = json.dumps(v, sort_keys=True, separators=(',', ':')); k = hashlib.sha3_256(v.encode()).hexdigest()
        r = s.ask(q='put', key=k, value=v)
        if 'error' in r: raise RuntimeError(f'put refused: {r}')
        say(s.name, f'listed item {n}', k[:8]); return k, v
    def sees(s, k):
        try:
            c = sqlite3.connect(f'file:{s.db}?mode=ro', uri=True, timeout=5)
            try: return k in [r[0] for r in c.execute("SELECT DISTINCT key FROM mappings WHERE content = 'listing'")]
            finally: c.close()
        except sqlite3.OperationalError: return False

def first_line(node, pattern, t0):
    """seconds after t0 of the first log line (of the current start) that matches"""
    for line in node.text().split('\n'):
        if re.search(pattern, line):
            h, m, sec = line[:10].split(':')
            d = datetime.datetime.fromtimestamp(t0, datetime.timezone.utc)
            x = (int(h) * 3600 + int(m) * 60 + float(sec)) - (d.hour * 3600 + d.minute * 60 + d.second + d.microsecond / 1e6)
            return round(x % 86400, 1)

def get(buyer, item, t0, every=30, tries=5):
    """IPC get until the value arrives"""
    log = []
    for _ in range(tries):
        a = time.time(); g = buyer.ask(q='get', key=item[0]); ok = g.get('value') == item[1]
        log.append([round(a - t0, 1), 'ok' if ok else str(g.get('error')), g.get('s')])
        if ok: return round(time.time() - t0, 1), log
        time.sleep(every)
    return None, log

def done(letter, short, **more):
    R[letter] = dict(short=short, **more)
    (OUT / f'{letter}.txt').write_text(short + '\n')
    say('RESULT', letter, json.dumps(R[letter]))

def frozen(buyer, seller, item, freeze, pre):
    if not item or pre is None:
        done('C', 'freeze skipped (the buyer could not get the listing before it)'); return
    comm = pathlib.Path(f'/proc/{seller.p.pid}/comm').read_text().strip()
    assert comm == 'neroshopd', f'would pause {comm}, not the daemon'
    blog = buyer.log.stat().st_size; a = time.time()
    os.kill(seller.p.pid, signal.SIGSTOP)
    try:
        _, down = get(buyer, item, a, tries=1, every=0)
        say('asked while the seller was paused:', down)
        time.sleep(max(0, freeze - (time.time() - a)))
    finally:
        os.kill(seller.p.pid, signal.SIGCONT)
    t0 = time.time(); say('seller resumed after', round(t0 - a), 's')
    time.sleep(10); got = None; tries = []
    while got is None and time.time() - t0 < CLIMIT:
        seller.alive(); buyer.alive()
        got, log = get(buyer, item, t0, tries=1, every=0); tries += log
        if got is None: time.sleep(30)
    tail = buyer.log.read_bytes()[blog:].decode(errors='replace')
    done('C', (f'get {got}s after resume' if got else f'NOT GOT in {CLIMIT}s') + f' ({len(tries)} tries, first at 10s), paused {freeze}s',
         start=utc(t0), freeze=freeze, limit=CLIMIT, got=got, tries=tries, get_while_paused=down, get_before=pre,
         asked_failed=down[0][1] != 'ok', provider_timeouts=tail.count('did not respond'))

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for b in (NODE, SEEDB):
        h = run(b, '--help'); assert h.returncode == 0, f'{b} --help: {h.returncode} {h.stderr[-500:]}'
    run('docker', 'pull', '-q', 'alpine:3.20')
    key = moneysig.Key()

    # --- seed ---
    seed = Node('seed', SEEDB); onion = seed.make_onion(); seed.use(onion); seed.start(ipc=False)
    assert seed.addr == onion
    if not until(lambda: seed.alive() and seed.tor_up(), 300): raise RuntimeError('TOR: seed did not bootstrap')
    time.sleep(90)   # until others can reach it

    # --- the seller's earlier session: it lists item 1 and goes offline ---
    seller = Node('seller', NODE, FAKE_SEED); seller.start()
    if not until(lambda: seller.alive() and seller.tor_up(), 300): raise RuntimeError('TOR: seller did not bootstrap')
    item1 = seller.list(key, 1); time.sleep(5); seller.stop(); seller.use(onion)

    # --- the buyer comes online first ---
    buyer = Node('buyer', NODE, onion)
    for attempt in range(1, 5):
        buyer.start(); t = buyer.t
        if not until(lambda: buyer.alive() and buyer.tor_up(), 300): raise RuntimeError('TOR: buyer did not bootstrap')
        if until(lambda: buyer.alive() and seed.knows(buyer), 240): break
        say('buyer did not join (attempt', attempt, ')'); buyer.stop(); time.sleep(10)
    else: raise RuntimeError('JOIN: the buyer never reached the seed node')
    R['buyer'] = dict(join_attempts=attempt, joined_after=first_line(seed, re.escape(buyer.addr) + ' added to routing table', t))
    say('buyer joined', json.dumps(R['buyer']))
    time.sleep(60)

    # --- A: the seller comes online ---
    fails = []
    for attempt in range(1, 4):
        seller.start(); t0 = seller.t
        met = lambda: seed.knows(seller) or buyer.knows(seller) or buyer.sees(item1[0])
        if until(lambda: seller.alive() and buyer.alive() and met(), 240): break
        fails.append(dict(at=utc(t0), tor_up=seller.tor_up())); say('seller did not join within 240 s (attempt', attempt, ')')
        if attempt < 3: seller.stop(); time.sleep(10)
    seen = None
    if until(lambda: seller.alive() and buyer.alive() and buyer.sees(item1[0]), max(1, LIMIT - (time.time() - t0))):
        seen = round(time.time() - t0, 1)
    info = dict(start=utc(t0), limit=LIMIT, seen=seen, seen_at=seen and utc(t0 + seen), seller_join_attempts=attempt, failed_joins=fails,
                seller_tor_up=first_line(seller, 'Bootstrapped 100%', t0), buyer_knows_seller=buyer.knows(seller),
                seller_knows_buyer=seller.knows(buyer), seed_knows_seller=seed.knows(seller))
    if seen is not None:
        info['get'], info['get_tries'] = get(buyer, item1, t0)
        short = f'seen {seen}s, get {info["get"]}s'
    elif not (info['buyer_knows_seller'] or info['seller_knows_buyer']):
        short = f'NOT SEEN in {LIMIT}s (buyer and seller never met)'
    else: short = f'NOT SEEN in {LIMIT}s (peers met)'
    if attempt > 1: short += f', seller join attempts {attempt}'
    done('A', short, **info)

    # --- B: the seller adds item 2 while both are online ---
    time.sleep(15); t0 = time.time(); item2 = seller.list(key, 2)
    seen = None
    if until(lambda: seller.alive() and buyer.alive() and buyer.sees(item2[0]), LIMIT): seen = round(time.time() - t0, 1)
    info = dict(start=utc(t0), limit=LIMIT, seen=seen, seen_at=seen and utc(t0 + seen), item1_visible=buyer.sees(item1[0]),
                buyer_knows_seller=buyer.knows(seller), seller_knows_buyer=seller.knows(buyer))
    if seen is not None:
        info['get'], info['get_tries'] = get(buyer, item2, t0)
        short = f'seen {seen}s, get {info["get"]}s'
    else: short = f'NOT SEEN in {LIMIT}s' + ('' if info['buyer_knows_seller'] or info['seller_knows_buyer'] else ' (buyer and seller never met)')
    done('B', short, **info)

    # --- C: the seller restarts ---
    item = item1 if buyer.sees(item1[0]) else item2 if buyer.sees(item2[0]) else None
    pre = get(buyer, item, time.time(), tries=2)[0] if item else None
    freeze = int(os.environ.get('FREEZE', '0'))
    if freeze:
        frozen(buyer, seller, item, freeze, pre); return
    seller.stop()
    # DOWNASK=1: the buyer asks once while the seller is closed, so the first request fails for certain
    down = None
    if item and os.environ.get('DOWNASK') == '1':
        time.sleep(5); got_down, down = get(buyer, item, time.time(), tries=1, every=0)
        say('asked while the seller was closed:', down)
    time.sleep(PAUSE)
    tw = run(*seller.ns('cat', '/proc/net/tcp')).stdout   # state 06 = TIME_WAIT on local port 50881 (C6C1)
    time_wait = sum(1 for l in tw.splitlines() if len(l.split()) > 3 and l.split()[1].endswith(':C6C1') and l.split()[3] == '06')
    blog = buyer.log.stat().st_size
    seller.start(); t0 = seller.t
    port = until(lambda: re.search(r'Listening on 127\.0\.0\.1:(\d+)', seller.text()), 30)
    port = port and int(port.group(1))
    say('seller is back after a pause of', PAUSE, 's, listening on port', port, 'TIME_WAIT sockets on 50881 before the start:', time_wait)
    base = dict(start=utc(t0), pause=PAUSE, limit=CLIMIT, port_after_restart=port, time_wait_before_start=time_wait, get_before_restart=pre, get_while_closed=down)
    if not item:
        done('C', f'port {port} after restart; get skipped (the buyer never saw a listing)', **base); return
    time.sleep(60); got = None; tries = []
    while got is None and time.time() - t0 < CLIMIT:
        seller.alive(); buyer.alive()
        got, log = get(buyer, item, t0, tries=1, every=0); tries += log
        if got is None: time.sleep(30)
    tail = buyer.log.read_bytes()[blog:].decode(errors='replace')
    done('C', (f'get {got}s' if got else f'NOT GOT in {CLIMIT}s') + f' ({len(tries)} tries, first at 60s), pause {PAUSE}s, port {port}',
         got=got, got_at=got and utc(t0 + got), tries=tries, still_listed=buyer.sees(item[0]),
         provider_timeouts=tail.count('did not respond'), **base)

try:
    OUT.mkdir(parents=True, exist_ok=True); ROOT.mkdir(parents=True, exist_ok=True)
    nodes = []
    init = Node.__init__
    def track(s, *a, **k): nodes.append(s); init(s, *a, **k)
    Node.__init__ = track
    main()
except Exception as e:
    R['error'] = repr(e)[:1500]; say('ERROR', R['error']); traceback.print_exc()
    for l in 'ABC':
        if l not in R: (OUT / f'{l}.txt').write_text('ERROR ' + str(e).split(':')[0] + '\n')
finally:
    (OUT / 'results.json').write_text(json.dumps(R, indent=1))
    for n in nodes:
        try: n.stop()
        except Exception as e: say('stop', n.name, e)
    print('SUMMARY', json.dumps(R), flush=True)
