#!/usr/bin/env python3
"""Main and this branch in real windows on the same machine: perf.py MODE N APPS OUT (root, Linux, throw-away machine).
APPS has base/ and new/, each with neroshop, neroshopd and driver.so. The two take turns, REPS times (3).

MODE  ui       startup and everyday actions with N listings on our own node
      slow     the same with 100 ms added to every request to neroshopd and to every reply (peers.py)
      offline  home when 0, 4 or 12 of the first listings belong to sellers that do not answer (peers.py)
      late     home when the window opens before there are peers (peers.py)
      steady   a refresh while the catalog is scrolled, neroshopd that does not answer, and Connect without a local monerod
      peers    the same with real nodes: seller and seed are stopped, then go on

Every person has a network namespace without a route out, so nobody reaches any network. The only bootstrap node is an
own neroshopd; its onion address replaces the public one. SIMULATED: Tor (./faketor, no delays), the price service
(./rates.py). The listings are copies of one real listing made by the program, with other names, prices, sellers and
keys (their signatures do not verify; reading does not check them). Rendering: Qt Quick software backend, no GPU."""
import base64, datetime, json, os, pathlib, pty, random, re, secrets, shutil, signal, socket, sqlite3, statistics, struct, subprocess as sp, sys, threading, time, traceback, uuid

for name in [n for n in os.environ if n not in ('PATH', 'TERM', 'BUNDLE_REP', 'BUNDLE_PART')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, N, APPS, OUT = sys.argv[1], int(sys.argv[2]), pathlib.Path(sys.argv[3]).resolve(), pathlib.Path(sys.argv[4]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, NET, TMP = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), pathlib.Path('/srv/net'), pathlib.Path('/srv/tmp')
APP = APPS / 'base'; REPS = 3
# One machine does one repetition (BUNDLE_REP) and one part of a mode (BUNDLE_PART); summary.py puts them together. Main and
# this branch always run next to each other on the same machine, and take turns in who goes first.
RUNS = [int(os.environ['BUNDLE_REP'])] if os.environ.get('BUNDLE_REP') else list(range(REPS))
def parts(*all_): return [p for p in all_ if os.environ.get('BUNDLE_PART') in (None, '', str(p))]
def use(kind):
    global APP
    APP = APPS / kind
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
R = {'mode': MODE, 'n': N, 'runs': [], 'errors': []}
running, seed_onion = [], ['']
for d in (OUT / 'shots', OUT / 'prof', LOOP, ROOT, NET, TMP): d.mkdir(parents=True, exist_ok=True)

def say(*a): print(datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)
def now_ms(): return time.monotonic() * 1000
def need(ok, what):
    if not ok: raise RuntimeError(what)
    return ok
def until(f, sec, what, step=1.0):
    end = time.time() + sec
    while True:
        r = f()
        if r: return r
        need(time.time() < end, 'timeout: ' + what); time.sleep(step)
def start(cmd, log, env=None):
    p = sp.Popen([str(c) for c in cmd], stdin=sp.DEVNULL, stdout=open(OUT / log, 'ab'), stderr=sp.STDOUT, env={**os.environ, **(env or {})}, start_new_session=True)
    running.append(p); return p
def stop(p, sec=20):
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGCONT); os.killpg(p.pid, signal.SIGTERM)
        try: p.wait(sec)
        except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()
def save(): (OUT / 'result.json').write_text(json.dumps(R, indent=1, default=str))
def comm(pid):
    try: return pathlib.Path(f'/proc/{pid}/comm').read_text().strip()
    except OSError: return ''

class Person:
    def __init__(s, name, screen=None):
        s.name, s.screen, s.sock, s.app, s.daemon, s.words, s.ipc = name, screen, None, None, None, None, None
        s.variant = {}; s.program_name = 'seednode' if name == 'seed' else 'neroshopd' # so that pgrep neroshopd does not see the seed
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        (s.home / 'root/pics').mkdir(); s.log = OUT / f'{name}-daemon.log'; s.log.touch(); s.mark = 0; s.guilog = OUT / f'{name}-gui.log'
        sp.run(['ip', 'netns', 'add', name], check=True); sp.run(['ip', '-n', name, 'link', 'set', 'lo', 'up'], check=True)
        if screen:
            start(s.ns(sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on'), 'rates.log')
            if name == 'buyer' and MODE in ('offline', 'late', 'latecat', 'slow'):
                start(s.ns(sys.executable, HERE / 'peers.py', NET / 'peers.json', APP / 'pb', OUT / 'peers.log'), 'peers.out')
                sp.run(s.ns('iptables', '-t', 'nat', '-A', 'OUTPUT', '-p', 'tcp', '-d', '127.0.0.1', '--dport', '50880', '-m', 'mark', '!', '--mark', '1', '-j', 'REDIRECT', '--to-ports', '50999'), check=True)
            start(['Xvfb', screen, '-screen', '0', '1600x1200x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text('{}')
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
    def ns(s, *c): return ['ip', 'netns', 'exec', s.name] + [str(x) for x in c]
    def cmd(s, *c): return s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && mount --bind {NET}/hosts /etc/hosts && cd /home/root && exec "$@"', 'sh', *c)
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(APP), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def program(s, src, dest=None):
        """a copy of the program in which the public bootstrap address is our own seed"""
        f = s.home / (dest or src)
        if s.variant.get(str(f)) != APP:
            s.variant[str(f)] = APP; f.unlink(missing_ok=True)
            data = (APP / src).read_bytes(); need(src == 'neroshop' or data.count(PUBLIC_ONION), 'no bootstrap address in ' + src)
            f.write_bytes(data.replace(PUBLIC_ONION, seed_onion[0].encode())); f.chmod(0o755)
        return '/home/' + (dest or src)
    def text(s):
        with open(s.log, 'rb') as f: f.seek(s.mark); return re.sub(r'\x1b\[[0-9;]*m', '', f.read().decode(errors='replace'))
    def listens(s, port): return f':{port} ' in sp.run(s.ns('ss', '-Hltn'), capture_output=True, text=True).stdout
    def start_daemon(s, wrap=()):
        s.mark = s.log.stat().st_size; m, f = pty.openpty(); program = s.program('neroshopd', s.program_name)
        s.daemon = sp.Popen(s.cmd(*wrap, program), stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, env={**os.environ, **s.env()}, start_new_session=True)
        running.append(s.daemon); os.close(f)
        def copy():
            buf = b''
            with open(s.log, 'ab', buffering=0) as o:
                while True:
                    try: b = os.read(m, 65536)
                    except OSError: return
                    if not b: return
                    *lines, buf = (buf + b).split(b'\n')
                    for l in lines:
                        if o.tell() < 3_000_000: o.write(l[:300].rstrip(b'\r') + b'\n')
        threading.Thread(target=copy, daemon=True).start()
        def up():
            need(s.daemon.poll() is None, f'{s.name}: neroshopd exited: {s.text()[-800:]}')
            return s.listens(50881) and (s.name == 'seed' or s.listens(50880))
        until(up, 300, f'{s.name}: neroshopd does not start', 0.2)
    def signal_daemon(s, sig): os.killpg(s.daemon.pid, sig)
    def pids(s, name):
        out = sp.run(['ip', 'netns', 'pids', s.name], capture_output=True, text=True).stdout.split()
        return [int(p) for p in out if comm(p) == name]
    def holder(s):
        s.ipc = sp.Popen(s.ns('python3', HERE / 'ipc.py', APP / 'pb'), stdin=sp.PIPE, stdout=sp.PIPE, text=True, start_new_session=True)
        running.append(s.ipc); need('error' not in s.call('hold'), 'no IPC')
    def release(s):
        if s.ipc: s.ipc.stdin.close(); s.ipc.wait(30); s.ipc = None
    def call(s, do, **q):
        s.ipc.stdin.write(json.dumps({'do': do, **q}) + '\n'); s.ipc.stdin.flush(); return json.loads(s.ipc.stdout.readline())
    def open(s, wrap=(), wait=True):
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True); program = s.program('neroshop')
        s.program('neroshopd', 'root/neroshopd') # the window starts ./neroshopd itself if there is none
        s.spawned = now_ms()
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so', f'CLICK_SOCKET={path}', *wrap, program), f'{s.name}-gui.log.raw',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'QT_QUICK_BACKEND': 'software', 'QSG_RENDER_LOOP': 'basic', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
        def join():
            need(s.app.poll() is None, f'{s.name}: neroshop exited with {s.app.returncode}')
            try: s.sock = socket.socket(socket.AF_UNIX); s.sock.settimeout(900); s.sock.connect(str(path)); return True
            except OSError: return None
        until(join, 180, f'{s.name}: window did not open', 0.02); s.buf = b''
        if wait: s.wait(id='newUserButton')
    def gui_pid(s): return until(lambda: s.pids('neroshop') or s.pids('heaptrack_neroshop'), 20, 'no gui pid')[0]
    def daemon_pid(s): return until(lambda: s.pids('neroshopd'), 60, 'no daemon pid', 0.2)[0]
    def close_window(s):
        if s.app:
            s.sock.close(); stop(s.app, 120); s.app = None
    def stop_all(s):
        s.close_window(); s.release()
        if s.daemon: stop(s.daemon, 10); s.daemon = None
        for _ in range(100):
            left = s.pids('neroshopd') + s.pids(s.program_name)
            if not left: return
            time.sleep(0.2)
        for p in left:
            try: os.kill(p, signal.SIGKILL)
            except OSError: pass
        time.sleep(1)
    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def ev(s, expr, **q):
        r = s.ask('eval', expr=expr, **q); need(r.get('ok'), f'{s.name}: eval {expr} {q}: {r}'); return r.get('value')
    def wait(s, sec=60, **q): return until(lambda: s.find(**q), sec, f'{s.name}: {q} not on the screen', 0.3)
    def click(s, **q):
        s.wait(**q); r = s.ask('click', **q); need(r.get('ok'), f'{s.name}: click {q}: {r}'); time.sleep(0.5)
    def type(s, value, **q):
        s.wait(**q); r = s.ask('type', value=value, **q); need(r.get('ok'), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def shot(s, what):
        time.sleep(0.3)
        sp.run(['import', '-display', s.screen, '-window', 'root', '-crop', '1500x1150+0+0', '-resize', '1200x', str(OUT / 'shots' / f'{MODE}-n{N}-{what}.png')], check=True, timeout=120)
    def register(s):
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
        s.click(id='registerButton'); s.wait(120, id='walletButton'); time.sleep(3)
    def reveal(s, **q):
        for _ in range(80):
            f = s.wait(**q)[q.get('nth', 0)]
            if f['whole'] and f['shown']:
                time.sleep(0.25); g = s.wait(**q)[q.get('nth', 0)]
                if g['y'] == f['y']: return g
                continue
            s.ask('wheel', x=750, y=620, delta=-120 if f['y'] > 600 else 120, **q); time.sleep(0.15)
        raise RuntimeError(f'{s.name}: cannot scroll to {q}')
    def fill_login(s):
        # the default window is too small to show "Recently added" below the categories
        need(s.ask('resize', w=1500, h=1150).get('ok'), 'no window to resize'); time.sleep(1)
        s.click(id='restoreFromSeedButton'); s.type(s.words, id='seedInput'); s.type('1', id='walletRestoreHeightField'); time.sleep(1)
    def act(s, do=None, until_=(), daemon=0, **kw):
        r = s.ask('act', do=do or {}, until=list(until_), daemon=daemon, **kw)
        return r
    def db(s): return s.cfg / 'datastore/data.sqlite3' if (s.cfg / 'datastore/data.sqlite3').exists() else next(s.cfg.glob('**/data.sqlite3'))

def prepare():
    (NET / 'hosts').write_text('127.0.0.1 localhost\n127.0.0.1 api.coinmarketcap.com\n')
    sp.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=api.coinmarketcap.com',
            '-addext', 'subjectAltName=DNS:api.coinmarketcap.com', '-keyout', str(NET / 'key.pem'), '-out', str(NET / 'cert.pem')], check=True, capture_output=True)
    pathlib.Path('/usr/local/share/ca-certificates/perf1.crt').write_bytes((NET / 'cert.pem').read_bytes())
    sp.run(['update-ca-certificates'], check=True, capture_output=True)
    (NET / 'rates.on').touch()
    start([sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on', LOOP / 'api.coinmarketca-443'], 'rates.log')

# ------------------------------------------------------------------ fixture: real accounts and records, then N copies
CATEGORIES = [(1, 'Food & Beverages'), (2, 'Electronics'), (3, 'Home, Furniture & Appliances'), (7, 'Books'), (8, 'Movies & TV Shows'),
              (9, 'Music & Vinyl'), (10, 'Apparel'), (12, 'Toys & Games'), (15, 'Stationery & Office Supplies'), (16, 'Tools & Home Improvement')]
def seed_node():
    prepare()
    seed = Person('seed'); hs = seed.cfg / 'tor/hidden_service'; hs.parent.mkdir(parents=True, exist_ok=True); hs.mkdir(mode=0o700)
    (hs / 'hostname').write_text(base64.b32encode(os.urandom(35)).decode().lower() + '.onion\n')
    seed_onion[0] = (hs / 'hostname').read_text().strip(); need(len(seed_onion[0]) == len(PUBLIC_ONION), 'onion length')
    seed.start_daemon(); say('seed node runs')
    return seed
def rows_of(db, key): return db.execute('SELECT search_term, key, content FROM mappings WHERE key = ?', (key,)).fetchall()
def records(person, metadata):
    db = sqlite3.connect(person.db(), timeout=30); out = []
    for key, value in db.execute('SELECT key, value FROM hash_table'):
        v = json.loads(value)
        if v.get('metadata') == metadata: out.append((key, v, rows_of(db, key)))
    db.close(); return out
def photo(person):
    sp.run(['convert', '-seed', '7', '-size', '800x600', 'plasma:fractal', str(person.home / 'root/pics/p.png')], check=True)
LIST = '''(function() { var keys = []; var image = Backend.uploadImageToObject("/home/root/pics/p.png", 0);
    for (var i = %d; i < %d; i++) { var k = User.listProduct("Template mug " + i, "A sturdy mug for testing. Holds coffee or tea.", 0.4, [], "", 1, [], ["handmade", "gift"], [image],
        5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], []);
        if (k) { Backend.saveProductThumbnail(image.source, k); Backend.saveProductImage(image.source, k); keys.push(k); } }
    return keys.length; })()'''

def fixture():
    seed = seed_node()
    buyer, seller = Person('buyer', ':11'), Person('seller', ':12')
    for p in (buyer, seller):
        photo(p); p.start_daemon(); until(lambda: 'RECEIVED from' in p.text(), 120, 'the seed does not answer', 0.5); p.holder(); p.open(); p.register(); say(p.name, 'registered')
    buyer_id = buyer.ev('User.getId()'); seller_id = seller.ev('User.getId()')
    buyer_public = next(f for f in (buyer.cfg / 'keys').glob('*.pub')).read_text()
    need(seller.ev(LIST % (0, 1)) == 1, 'template not listed'); time.sleep(5)
    key, listing, maps = until(lambda: records(seller, 'listing'), 60, 'no listing record')[0]
    for i in range(15):
        seller.ev(f'User.sendMessage({json.dumps(buyer_id)}, "perf message {i}, about the mug you asked for", {json.dumps(buyer_public)})'); time.sleep(0.3)
    buyer.ev(f'User.rateItem({json.dumps(listing["id"])}, 4, "good mug, arrived quickly")'); buyer.ev(f'User.rateSeller({json.dumps(seller_id)}, 1, "fine seller")'); time.sleep(8)
    # the sender's node keeps a copy of what it sends; they are written into the buyer's database with the rest
    messages = until(lambda: len(m := records(seller, 'message')) >= 15 and m, 90, 'no message records')
    T = {'listing': (key, listing, maps), 'seller': next(r for r in records(seller, 'user') if r[1]['monero_address'] == seller_id),
         'rating': until(lambda: records(buyer, 'product_rating'), 60, 'no rating')[0], 'seller_rating': until(lambda: records(buyer, 'seller_rating'), 60, 'no seller rating')[0]}
    (OUT / 'template.json').write_text(json.dumps(T, indent=1))
    T['messages'] = messages
    pictures = next(seller.cfg.glob(f'**/listings/{key}'))
    buyer.stop_all(); seller.stop_all(); stop(seed.daemon)
    for f in seed.cfg.glob('**/data.sqlite3*'): f.unlink()
    say('template ready'); return seed, buyer, seller, T, pictures

def copies(buyer, T, pictures, n):
    """n listings, n product ratings, about n/10 sellers in the database of the buyer's node"""
    rng = random.Random(1); hex64 = lambda: '%064x' % rng.getrandbits(256)
    ukey, listing, maps = T['listing']; _, seller, smaps = T['seller']; _, rating, rmaps = T['rating']; _, srating, srmaps = T['seller_rating']
    old_seller = listing['seller_id']; old_name = listing['product']['name']; old_cat = listing['product']['category']; old_id = listing['id']; old_pid = listing['product'].get('id', '')
    db = sqlite3.connect(buyer.db(), timeout=60)
    db.execute("DELETE FROM hash_table WHERE key IN (SELECT key FROM mappings WHERE content IN ('listing','product_rating'))")
    db.execute("DELETE FROM mappings WHERE content IN ('listing','product_rating')")
    def put(key, value, rows, swap):
        db.execute('INSERT OR REPLACE INTO hash_table (key, value) VALUES (?, ?)', (key, json.dumps(value, separators=(',', ':'))))
        db.executemany('INSERT INTO mappings VALUES (?, ?, ?)', [(swap.get(t, t), key, c) for t, _, c in rows])
    for k, v, r in [T['seller']] + T.get('messages', []):
        db.execute('DELETE FROM mappings WHERE key = ?', (k,)); put(k, v, r, {})
    big = max(10, n // 100); nsellers = max(1, n // 10)
    others = ['5' + ''.join(rng.choice('123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz') for _ in range(94)) for _ in range(nsellers - 1)]
    for i, s in enumerate(others):
        v = dict(seller, monero_address=s, display_name=f'Seller{i:05}')
        put(hex64(), v, smaps, {old_seller: s, seller.get('display_name', ''): v['display_name']})
    base = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    img = pictures
    listings_dir = buyer.cfg / str(pictures.parent).split('/.config/neroshop/')[1]
    counts = {'all': n, 'mug': 0, 'cat10': 0, 'big_seller': big}
    nouns = ['mug', 'lamp', 'chair', 'poster', 'jacket']
    for i in range(n):
        v = json.loads(json.dumps(listing)); key = hex64(); lid = str(uuid.UUID(int=rng.getrandbits(128), version=4)); pid = str(uuid.UUID(int=rng.getrandbits(128), version=4))
        sid = old_seller if i < big else others[(i - big) % len(others)] if others else old_seller
        cid, cat = CATEGORIES[i % len(CATEGORIES)]
        noun = nouns[(i // len(CATEGORIES)) % len(nouns)]; name = f'{rng.choice(["Blue", "Red", "Old", "Small", "Large", "Green"])} {noun} {i:05}'
        counts['mug'] += noun == 'mug'; counts['cat10'] += cid == 10
        v['id'] = lid; v['seller_id'] = sid; v['product']['name'] = name; v['product']['category'] = cat
        if old_pid: v['product']['id'] = pid
        price = round(rng.uniform(0.01, 30), 4)
        v['price'] = price; v['currency'] = 'XMR' if i % 3 else 'USD'
        if v['currency'] == 'USD': v['price'] = round(price * 20, 2)
        # the newest ones belong to the seller whose page is opened
        v['date'] = (base + datetime.timedelta(seconds=(10_000_000 - i) if i < big else rng.randrange(9_000_000))).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        swap = {old_id: lid, old_seller: sid, old_name: name, old_cat: cat}
        if old_pid: swap[old_pid] = pid
        put(key, v, maps, swap)
        rv = json.loads(json.dumps(rating).replace(old_id, lid)); rv['stars'] = 1 + i % 5
        put(hex64(), rv, rmaps, {old_id: lid})
        d = listings_dir / key; d.mkdir(parents=True)
        for f in img.iterdir(): os.link(f, d / f.name)
    for i in range(20):
        put(hex64(), dict(srating, comments=f'fine seller {i}'), srmaps, {})
    db.commit()
    counts.update({'mappings': db.execute('SELECT COUNT(*) FROM mappings').fetchone()[0], 'records': db.execute('SELECT COUNT(*) FROM hash_table').fetchone()[0]})
    db.execute('PRAGMA wal_checkpoint(TRUNCATE)'); db.close()
    return counts

def build_world(n):
    seed, buyer, seller, T, pictures = fixture()
    # the pictures of the template live in the seller's home
    stash = TMP / 'pictures' / pictures.name; shutil.copytree(pictures, stash)
    rel = pictures.relative_to(seller.cfg)
    listings_dir = buyer.cfg / rel.parent; listings_dir.mkdir(parents=True, exist_ok=True)
    local = listings_dir / '_template'; shutil.copytree(stash, local, dirs_exist_ok=True)
    counts = copies(buyer, T, local, n)
    snap = TMP / 'data.sqlite3'; shutil.copy(buyer.db(), snap)
    R['data'] = counts; say('data', counts); save()
    return seed, buyer, T, counts, snap

def restore(buyer, snap):
    db = buyer.db()
    for suffix in ('', '-wal', '-shm'): pathlib.Path(str(db) + suffix).unlink(missing_ok=True)
    shutil.copy(snap, db)
def fresh_seed(seed, silent):
    if seed.daemon: stop(seed.daemon, 10); seed.daemon = None
    for f in seed.cfg.glob('**/data.sqlite3*'): f.unlink()
    seed.start_daemon()
    if silent: seed.signal_daemon(signal.SIGSTOP) # it accepts connections and never answers, so the node under test stays quiet

# ------------------------------------------------------------------ actions
def img(n): return {'name': f'{n}img', 'images': n}
def page(t): return {'name': 'page', 'type': t}
def count(n): return {'name': 'all', 'expr': f'!!currentItem && !!currentItem.model && currentItem.model.count >= {n}'}
def click(**q): return {'op': 'click', **q}
def ev(expr, **q): return {'op': 'eval', 'expr': expr, 'id': 'pageStack', **q}
def startup(buyer, seed, snap, wrap=(), shots=False):
    restore(buyer, snap); fresh_seed(seed, silent=True)
    buyer.open(wrap=wrap, wait=False)
    socket_ms = now_ms() - buyer.spawned
    daemon = None; port_ms = None
    end = time.time() + 180
    while port_ms is None and time.time() < end:
        if buyer.listens(50880): port_ms = now_ms() - buyer.spawned
        else: time.sleep(0.02)
    buyer.wait(id='newUserButton'); ready_ms = now_ms() - buyer.spawned
    stats = buyer.ask('stats'); daemon = buyer.daemon_pid()
    out = {'spawn_to_first_frame_ms': stats['first_frame'] - buyer.spawned if stats['first_frame'] else None,
           'spawn_to_event_loop_ms': socket_ms, 'spawn_to_login_page_ms': ready_ms, 'spawn_to_daemon_port_ms': port_ms}
    if shots: buyer.shot('00-start')
    return daemon, out

def actions(buyer, counts, daemon, hook, shots, results):
    n = counts['all']
    def A(name, do, until_, timeout=60000, shot=None, **kw):
        with hook(name):
            r = buyer.act(do, until_, daemon, timeout=timeout, **kw)
        results[name] = r
        say(f'{name}: first frame {r["first_frame_ms"]:.0f} conds {({k: round(v) for k, v in r["conds"].items()})} stall {r["stall_max_ms"]:.0f} blocked {r["blocked_ms"]:.0f} settled {r["settled_ms"]:.0f} {r["error"]} {"" if r["all_met"] else "NOT MET"}')
        if shots: buyer.shot(f'{shot or name.replace(" ", "_")}-{shots}')
        return r
    buyer.fill_login()
    home = [page('HomePage'), img(1), img(min(6, n))]
    need(A('01 login to home', click(id='loginButton'), home, shot='01-home', timeout=20000 if N <= 1000 else 45000)['all_met'], 'ENVIRONMENT: home does not show its six pictures, nothing after this is comparable')
    A('02 type in search box', {'op': 'type', 'id': 'searchField', 'value': 'mug'}, [], shot='02-typing')
    A('03 search', click(id='searchButton'), [img(1), count(min(counts['mug'], 1000))], shot='03-search')
    buyer.type('', id='searchField'); time.sleep(3)
    A('04 catalog all', click(id='searchButton'), [img(1), count(n)], shot='04-catalog')
    for label, value, tag in (('05 sort name', 'Name - A to Z', 'name'), ('06 sort price low', 'Price - Low to High', 'price'), ('07 sort newest', 'Most Recent', 'newest')):
        A(label, {'op': 'eval', 'id': 'sortBox', 'expr': f'(function() {{ currentIndex = find("{value}"); activated(currentIndex); return 1 }})()'}, [img(1)], shot='sort-' + tag)
    with hook('08 scroll catalog'):
        r = buyer.ask('scroll', type='CatalogGrid', steps=300, dy=40)
    ms = sorted(r['ms'])
    if ms:
        results['08 scroll catalog'] = {'frames': len(ms), 'median_ms': ms[len(ms) // 2], 'p95_ms': ms[int(len(ms) * .95)], 'max_ms': ms[-1]}
        say('scroll', results['08 scroll catalog'])
    if shots: buyer.shot('08-scrolled-' + shots)
    buyer.ask('scroll', type='CatalogGrid', steps=1, dy=-1e9); time.sleep(2) # back to the top
    A('09 open product', click(id='productImage', nth=0), [page('ProductPage'), {'name': 'button', 'text': 'Add to cart'}], shot='09-product')
    in_cart = int(buyer.ev('User.cartQuantity', id='cartButton')) # the cart is not empty in the second run
    A('10 add to cart', click(text='Add to cart', type='Button'), [{'name': 'cart', 'expr': f'User.cartQuantity >= {in_cart + 1}'}], shot='10-added')
    A('11 seller page', ev('currentItem.openSellerPage()'), [page('ProfilePage'), {'name': 'cards', 'id': 'listingsGrid', 'expr': f'count >= {counts["big_seller"]}'}], shot='11-seller')
    A('12 cart page', click(id='cartButton'), [page('CartPage')], shot='12-cart')
    A('13 messages page', click(id='messagesButton'), [page('MessagesPage'), {'name': 'msg', 'has': 'perf message'}], shot='13-messages')
    A('14 back to home', click(id='neroshopLogoImageButton'), home, shot='14-home-again')
    A('15 category', ev('(function() { if (Backend.getCategoryProductCount(10) <= 0) return 0; navBar.uncheckAllButtons(); pageStack.pushPageWithProperties("qrc:/qml/pages/CatalogPage.qml", {"categoryId": 10}, 0); return 1 })()'),
      [page('CatalogPage'), img(1), count(counts['cat10'])], shot='15-category')
    A('16 orders page', click(id='ordersButton'), [page('OrdersPage')], shot='16-orders')
    A('17 store page', click(id='shopButton'), [page('StorePage')], shot='17-store')
    A('18 home 3rd time', click(id='neroshopLogoImageButton'), home, shot='18-home-3')
    A('19 messages 2nd time', click(id='messagesButton'), [page('MessagesPage')], shot='19-messages-2')
    A('20 cart 2nd time', click(id='cartButton'), [page('CartPage')], shot='20-cart-2')
    return results

class nohook:
    def __init__(s, name): pass
    def __enter__(s): pass
    def __exit__(s, *a): pass

def ui():
    if MODE == 'slow': peers_config()
    seed, buyer, T, counts, snap = build_world(N)
    if MODE == 'slow': peers_config(delay_ms=100)
    for rep in RUNS:
        for kind in (('base', 'new') if rep % 2 == 0 else ('new', 'base')):
            say('=== run', rep + 1, kind); use(kind)
            try:
                daemon, out = startup(buyer, seed, snap, shots=False); say(out)
                run = {'kind': kind, 'startup': out, 'actions': {}}; R['runs'].append(run)
                actions(buyer, counts, daemon, nohook, kind if rep == RUNS[0] else '', run['actions'])
            except Exception as e:
                traceback.print_exc(); R['errors'].append(f'run {rep} {kind}: {e}')
                try: buyer.shot(f'FAILED-{rep}-{kind}')
                except Exception: pass
            buyer.stop_all(); save()

# ------------------------------------------------------------------ home and other nodes
def order_kinds(rep): return ('base', 'new') if rep % 2 == 0 else ('new', 'base')
def peers_config(**c): f = NET / 'peers.tmp'; f.write_text(json.dumps(c)); f.rename(NET / 'peers.json')
def listing_keys(path):
    db = sqlite3.connect(path); k = [x[0] for x in db.execute("SELECT DISTINCT key FROM mappings WHERE content = 'listing'")]; db.close(); return k
def listed(n): return {'name': f'{n}listed', 'id': 'categoryTile', 'expr': f'itemsRepeater.count >= {n}'} # in "Recently added"
def home_until(n): return [page('HomePage'), img(1), img(n)]
def offline():
    seed, buyer, T, counts, snap = build_world(N); keys = listing_keys(snap)
    for first in parts(0, 4, 12):
        for rep in RUNS:
            for kind in order_kinds(rep):
                use(kind); peers_config(remote=keys, offline=keys[:first], offline_ms=10000, online_ms=150, up=True)
                try:
                    daemon, out = startup(buyer, seed, snap); buyer.fill_login()
                    r = buyer.act(click(id='loginButton'), home_until(6), daemon, timeout=70000 if first else 20000, settle=300)
                    need(first or r['all_met'], f'ENVIRONMENT: nobody is offline, but home is not complete: {r["conds"]}')
                    # a search for the last listing while home is still waiting
                    q = buyer.act({'op': 'type', 'id': 'searchField', 'value': f'{N - 1:05}'}, [], daemon, settle=300)
                    f = buyer.act(click(id='searchButton'), [page('CatalogPage'), img(1)], daemon, timeout=30000, settle=300)
                    o = {'kind': kind, 'offline': first, 'rep': rep, 'conds': r['conds'], 'met': r['all_met'], 'search': f['conds'], 'search_met': f['all_met'], 'stall': r['stall_max_ms']}
                    R['runs'].append(o); say(o); 
                    if rep == RUNS[0]: buyer.shot(f'offline{first}-{kind}')
                except Exception as e: traceback.print_exc(); R['errors'].append(f'{first} {rep} {kind}: {e}')
                buyer.stop_all(); save()
def late():
    seed, buyer, T, counts, snap = build_world(N); keys = listing_keys(snap)
    for wait_s in parts(10, 60):
        for rep in RUNS:
            for kind in order_kinds(rep):
                use(kind); conf = dict(remote=keys, offline=[], offline_ms=10000, online_ms=150); peers_config(up=False, **conf)
                try:
                    daemon, out = startup(buyer, seed, snap); buyer.fill_login(); buyer.act(click(id='loginButton'), [page('HomePage')], daemon, timeout=60000, settle=300); t = time.time()
                    time.sleep(max(0, wait_s - (time.time() - t))); need(not [f for f in buyer.find(type='Image') if f.get('source', '').startswith('image://listing')], 'home is not empty before there are peers')
                    if rep == RUNS[0]: buyer.shot(f'late{wait_s}-{kind}-before')
                    peers_config(up=True, **conf); r = buyer.act({}, home_until(6), daemon, timeout=150000, settle=300)
                    o = {'kind': kind, 'peers_after_s': wait_s, 'rep': rep, 'conds': r['conds'], 'met': r['all_met'], 'stall': r['stall_max_ms']}; R['runs'].append(o); say(o)
                    if rep == RUNS[0]: buyer.shot(f'late{wait_s}-{kind}-after')
                except Exception as e: traceback.print_exc(); R['errors'].append(f'late {wait_s} {rep} {kind}: {e}')
                buyer.stop_all(); save()
def steady():
    seed, buyer, T, counts, snap = build_world(N)
    def prices():
        rows = json.loads(buyer.ev('(function() { var o = []; for (var i = 0; i < Math.min(60, catalogPage.model.count); i++) { var l = catalogPage.model.get(i); o.push([l.product_name, l.price, l.currency]) } return JSON.stringify(o) })()', id='sortBox'))
        xmr = [p if c == 'XMR' else p / 200 for _, p, c in rows]; return rows, len(rows) == 60 and all(a <= b + 1e-9 for a, b in zip(xmr, xmr[1:]))
    for rep in RUNS:
        for kind in order_kinds(rep):
            use(kind); o = {'kind': kind, 'rep': rep}; R['runs'].append(o)
            try:
                daemon, out = startup(buyer, seed, snap); buyer.fill_login(); buyer.act(click(id='loginButton'), home_until(6), daemon, timeout=60000)
                buyer.type('', id='searchField'); buyer.act(click(id='searchButton'), [page('CatalogPage'), img(1), count(N)], daemon, timeout=60000)
                buyer.act({'op': 'eval', 'id': 'sortBox', 'expr': '(function() { currentIndex = find("Price - Low to High"); activated(currentIndex); return 1 })()'}, [img(1)], daemon, settle=1500, timeout=60000)
                first, o['cheapest_first'] = prices(); buyer.ask('scroll', type='CatalogGrid', steps=12, dy=40); time.sleep(2)
                o['scrolled_to'] = buyer.ev('contentY', type='CatalogGrid'); need(o['scrolled_to'] > 300, f'not scrolled: {o}')
                buyer.ev('(function() { objectName = String(count); countChanged.connect(function() { objectName = String(Math.min(Number(objectName), count)) }); return 1 })()', type='CatalogGrid')
                if rep == RUNS[0]: buyer.shot(f'steady-{kind}-before-refresh')
                r = buyer.act({'op': 'eval', 'id': 'sortBox', 'expr': '(function() { catalogPage.model.queryChanged(); return 1 })()'}, [], daemon, settle=2500, timeout=30000)
                o.update(after_refresh=buyer.ev('contentY', type='CatalogGrid'), fewest_cards=int(buyer.ev('objectName', type='CatalogGrid')), cards=buyer.ev('count', type='CatalogGrid'), refresh_stall=r['stall_max_ms']); again, ok = prices(); o['same_order_after_refresh'] = ok and again == first
                if rep == RUNS[0]: buyer.shot(f'steady-{kind}-after-refresh')
                os.kill(daemon, signal.SIGSTOP) # neroshopd is alive, but does not answer. The footer asks every five seconds
                try:
                    never = [{'name': 'never', 'expr': 'false'}]
                    r = buyer.act({}, never, 0, timeout=17000); o['silent_daemon_stall'] = r['stall_max_ms']; o['silent_daemon_blocked'] = r['blocked_ms']; say(o)
                    r = buyer.act(click(id='settingsButton'), [{'name': 'open', 'id': 'pageStack', 'expr': 'settingsDialog.visible'}], 0, timeout=20000, settle=300); o['silent_daemon_settings_ms'] = r['conds']; need(r['all_met'], 'settings did not open')
                    if rep == RUNS[0]: buyer.shot(f'steady-{kind}-daemon-silent')
                finally: os.kill(daemon, signal.SIGCONT)
                time.sleep(3)
                # nobody listens on the monerod port here
                buyer.ev('(function() { settingsDialog.currentIndex = 1; settingsDialog.moneroNodeType = 1; if (!settingsDialog.visible) settingsDialog.open(); return 1 })()', id='pageStack'); time.sleep(1)
                buyer.wait(id='localNodeConnectButton', enabled=True); buyer.reveal(id='localNodeConnectButton')
                buyer.sock.settimeout(25)
                try:
                    for n in ('first', 'second'):
                        r = buyer.act(click(id='localNodeConnectButton'), [{'name': 'message', 'has': 'Could not connect to the local node'}], 0, timeout=15000, settle=300)
                        o['connect_' + n] = {'message': r['all_met'], 'after': r['conds'], 'stall': r['stall_max_ms']}
                        if rep == RUNS[0]: buyer.shot(f'steady-{kind}-local-node-{n}')
                        if r['all_met']: buyer.click(id='titleBarCloseButton'); time.sleep(1)
                except (TimeoutError, socket.timeout): o['connect_frozen'] = 'no answer from the window for 25 s'; buyer.shot(f'steady-{kind}-frozen-{rep}')
            except Exception as e: traceback.print_exc(); R['errors'].append(f'steady {rep} {kind}: {e}')
            say(o); buyer.stop_all(); save()
def latecat():
    """a category that is opened before there are peers: everything in it has to come later, once each"""
    seed, buyer, T, counts, snap = build_world(N); keys = listing_keys(snap); conf = dict(remote=keys, offline=[], offline_ms=10000, online_ms=150)
    LISTED = 'JSON.stringify((function() { var o = [], m = currentItem.model; for (var i = 0; i < m.count; i++) o.push(m.get(i).key); return o })())'
    for rep in RUNS:
        for kind in order_kinds(rep):
            use(kind); peers_config(up=False, **conf); o = {'kind': kind, 'rep': rep, 'expected': counts['cat10']}; R['runs'].append(o)
            try:
                daemon, out = startup(buyer, seed, snap); buyer.fill_login(); buyer.act(click(id='loginButton'), [page('HomePage')], daemon, timeout=60000, settle=300)
                buyer.act(ev('(function() { navBar.uncheckAllButtons(); pageStack.pushPageWithProperties("qrc:/qml/pages/CatalogPage.qml", {"categoryId": 10}, 0); return 1 })()'), [page('CatalogPage')], daemon, timeout=60000, settle=300)
                time.sleep(20); need(not json.loads(buyer.ev(LISTED, id='pageStack')), 'not empty without peers')
                if rep == RUNS[0]: buyer.shot(f'latecat-{kind}-before')
                peers_config(up=True, **conf); r = buyer.act({}, [img(1), count(counts['cat10'])], daemon, timeout=90000, settle=2000); got = json.loads(buyer.ev(LISTED, id='pageStack'))
                o.update(conds=r['conds'], complete=len(got) == counts['cat10'], twice=len(got) - len(set(got)), heading=[f['text'] for f in buyer.find(has='Results:')])
                if rep == RUNS[0]: buyer.shot(f'latecat-{kind}-after')
            except Exception as e: traceback.print_exc(); R['errors'].append(f'latecat {rep} {kind}: {e}')
            say(o); buyer.stop_all(); save()
def peers():
    seed = seed_node(); buyer, seller = Person('buyer', ':11'), Person('seller', ':12')
    for p in (buyer, seller):
        photo(p); p.start_daemon(); until(lambda: 'RECEIVED from' in p.text(), 120, 'the seed does not answer', 0.5); p.holder(); p.open(); p.register(); say(p.name, 'registered')
    need(seller.ev(LIST % (0, 8)) == 8, 'not listed')
    def known():
        db = sqlite3.connect(buyer.db(), timeout=30); n = db.execute("SELECT COUNT(DISTINCT key) FROM mappings WHERE content = 'listing'").fetchone()[0]; db.close(); return n == 8
    until(known, 120, 'the buyer does not hear of the listings'); buyer.stop_all(); snap = TMP / "data.sqlite3"; src, dst = sqlite3.connect(buyer.db()), sqlite3.connect(snap); src.backup(dst); src.close(); dst.close() # a plain copy misses what is still in the -wal file
    for rep in RUNS:
        for kind in order_kinds(rep):
            use(kind)
            try:
                restore(buyer, snap)
                for p in (seed, seller): p.signal_daemon(signal.SIGSTOP)
                buyer.start_daemon(); buyer.holder(); buyer.open(); daemon = buyer.daemon.pid; buyer.fill_login(); buyer.act(click(id='loginButton'), [page('HomePage')], daemon, timeout=60000, settle=300); time.sleep(20)
                before = buyer.act({}, [listed(1)], daemon, timeout=1000, settle=300)['all_met']
                for p in (seed, seller): p.signal_daemon(signal.SIGCONT)
                r = buyer.act({}, [listed(1), listed(6)], daemon, timeout=120000, settle=300)
                o = {'kind': kind, 'rep': rep, 'before': before, 'conds': r['conds'], 'met': r['all_met']}; R['runs'].append(o); say(o); buyer.shot(f'peers-{kind}-{rep}')
            except Exception as e: traceback.print_exc(); R['errors'].append(f'peers {rep} {kind}: {e}')
            finally:
                for p in (seed, seller): p.signal_daemon(signal.SIGCONT)
            buyer.stop_all(); save(); time.sleep(5)

try:
    {'ui': ui, 'slow': ui, 'offline': offline, 'late': late, 'peers': peers, 'steady': steady, 'latecat': latecat}[MODE]()
except BaseException as e:
    R['errors'].append('setup: ' + str(e)[:900]); say('FAILED setup', e); traceback.print_exc()
    for d in (':11', ':12'):
        sp.run(['import', '-display', d, '-window', 'root', str(OUT / 'shots' / f'FAILED-{d[1:]}.png')], capture_output=True, timeout=60)
finally:
    for p in reversed(running):
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    for f in OUT.glob('*.raw'):
        data = f.read_bytes(); (OUT / f.stem).write_bytes(data[:200000] + b'\n...\n' + data[-200000:]); f.unlink()
    save()
    for e in R['errors']: say('ERROR', e[:300])
sys.exit(bool(R['errors']))
