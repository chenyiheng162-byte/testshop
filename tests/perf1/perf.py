#!/usr/bin/env python3
"""MODE recv / recvgui compare the daemon of main (APP_DIR/main/neroshopd) with the one of perf/verify-once (APP_DIR/neroshopd).

Performance of neroshop 8e5dbf14 in real windows: perf.py MODE N APP_DIR OUT_DIR (root, Linux, throw-away machine).

MODE  ui       startup, everyday actions, catalog scrolling (3 runs)
      idle     5 minutes of doing nothing, with a silent peer and with a peer that answers (3 runs each)
      mem      resident memory over 100 products and 50 page switches (3 runs) + one run under heaptrack
      profile  the same actions once, with perf around each of them
      backend  neroshopd receives and stores 1,000 listings from a peer
N     number of listings in the database of the node under test

Every person has a network namespace without a route out, so nobody reaches any network. The only bootstrap node is an
own neroshopd; its onion address replaces the public one. SIMULATED: Tor (./faketor, no delays), the price service
(./rates.py). The listings are copies of one real listing made by the program, with other names, prices, sellers and
keys (their signatures do not verify; reading does not check them). Rendering: Qt Quick software backend, no GPU."""
import base64, datetime, json, os, pathlib, pty, random, re, secrets, shutil, signal, socket, sqlite3, statistics, struct, subprocess as sp, sys, threading, time, traceback, uuid

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, N, APP, OUT = sys.argv[1], int(sys.argv[2]), pathlib.Path(sys.argv[3]).resolve(), pathlib.Path(sys.argv[4]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, NET, TMP = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), pathlib.Path('/srv/net'), pathlib.Path('/srv/tmp')
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
counts_all = []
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
    build = 'new' # which neroshopd this person runs
    def __init__(s, name, screen=None):
        s.name, s.screen, s.sock, s.app, s.daemon, s.words, s.ipc = name, screen, None, None, None, None, None
        s.program_name = 'seednode' if name == 'seed' else 'neroshopd' # so that pgrep neroshopd does not see the seed
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        (s.home / 'root/pics').mkdir(); s.log = OUT / f'{name}-daemon.log'; s.log.touch(); s.mark = 0; s.guilog = OUT / f'{name}-gui.log'
        sp.run(['ip', 'netns', 'add', name], check=True); sp.run(['ip', '-n', name, 'link', 'set', 'lo', 'up'], check=True)
        if screen:
            start(s.ns(sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on'), 'rates.log')
            start(['Xvfb', screen, '-screen', '0', '1280x900x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text('{}')
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
    def ns(s, *c): return ['ip', 'netns', 'exec', s.name] + [str(x) for x in c]
    def cmd(s, *c): return s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && mount --bind {NET}/hosts /etc/hosts && cd /home/root && exec "$@"', 'sh', *c)
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(APP), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def program(s, src, dest=None):
        """a copy of the program in which the public bootstrap address is our own seed"""
        f = s.home / (dest or src)
        data = ((APP / 'main' / src) if src == 'neroshopd' and s.build == 'main' else APP / src).read_bytes()
        need(src == 'neroshop' or data.count(PUBLIC_ONION), 'no bootstrap address in ' + src)
        data = data.replace(PUBLIC_ONION, seed_onion[0].encode())
        if not f.exists() or f.read_bytes() != data: f.unlink(missing_ok=True); f.write_bytes(data); f.chmod(0o755)
        if s.name in ('buyer', 'recv', 'seller'): # perf looks for the files under the path the process sees
            h = pathlib.Path('/home') / (dest or src)
            if not h.parent.exists(): h.parent.mkdir(parents=True)
            shutil.copy(f, h)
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
        sp.run(['import', '-display', s.screen, '-window', 'root', '-crop', '1280x900+0+0', '-resize', '960x', str(OUT / 'shots' / f'{MODE}-n{N}-{what}.png')], check=True, timeout=120)
    def register(s):
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
        s.click(id='registerButton'); s.wait(120, id='walletButton'); time.sleep(3)
    def fill_login(s):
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
    R['data'] = counts; say('data', counts); save(); counts_all.append(counts['all'])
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
def recent(n): return {'name': 'recent', 'expr': f'count >= {min(n, 6)}', 'id': 'itemsRepeater'}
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

def actions(buyer, counts, daemon, hook, shots):
    n = counts['all']; results = {}
    def A(name, do, until_, timeout=240000, shot=None, **kw):
        with hook(name):
            r = buyer.act(do, until_, daemon, timeout=timeout, **kw)
        results[name] = r
        say(f'{name}: first frame {r["first_frame_ms"]:.0f} conds {({k: round(v) for k, v in r["conds"].items()})} stall {r["stall_max_ms"]:.0f} blocked {r["blocked_ms"]:.0f} settled {r["settled_ms"]:.0f} {r["error"]} {"" if r["all_met"] else "NOT MET"}')
        if shots: buyer.shot(shot or name.replace(' ', '_'))
        return r
    buyer.fill_login()
    home = [page('HomePage'), recent(n)]
    A('01 login to home', click(id='loginButton'), home, shot='01-home')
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
    if shots: buyer.shot('08-scrolled')
    buyer.ask('scroll', type='CatalogGrid', steps=1, dy=-1e9); time.sleep(2) # back to the top
    A('09 open product', click(id='productImage', nth=0), [page('ProductPage')], shot='09-product')
    A('10 add to cart', ev('User.addToCart(currentItem.model.key, 1)'), [{'name': 'cart', 'expr': 'User.cartQuantity >= 1'}], shot='10-added')
    A('11 seller page', ev('currentItem.openSellerPage()'), [page('ProfilePage')], shot='11-seller')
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
    seed, buyer, T, counts, snap = build_world(N)
    for rep in range(3):
        say('=== run', rep + 1)
        try:
            daemon, out = startup(buyer, seed, snap, shots=rep == 0); say(out)
            run = {'startup': out, 'actions': actions(buyer, counts, daemon, nohook, shots=rep == 0)}
            R['runs'].append(run)
        except Exception as e:
            traceback.print_exc(); R['errors'].append(f'run {rep}: {e}')
            try: buyer.shot(f'FAILED-{rep}')
            except Exception: pass
        buyer.stop_all(); save()

# ------------------------------------------------------------------ idle
def threads(pid):
    out = {}
    for t in pathlib.Path(f'/proc/{pid}/task').iterdir():
        try:
            f = (t / 'stat').read_text(); name = f[f.index('(') + 1:f.rindex(')')]; p = f[f.rindex(')') + 2:].split()
            st = dict(l.split(':\t', 1) for l in (t / 'status').read_text().splitlines() if ':\t' in l)
            out[t.name] = (name, (int(p[11]) + int(p[12])) * 1000 / os.sysconf('SC_CLK_TCK'), int(st['voluntary_ctxt_switches']), int(st['nonvoluntary_ctxt_switches']))
        except (OSError, KeyError, ValueError): pass
    return out
def io(pid): return {k: int(v) for k, v in (l.split(': ') for l in pathlib.Path(f'/proc/{pid}/io').read_text().splitlines())}
def idle_window(buyer, pids, seconds):
    a = {k: (threads(p), io(p)) for k, p in pids.items()}; frames = buyer.ask('stats')['frames']; t = time.time()
    time.sleep(seconds)
    b = {k: (threads(p), io(p)) for k, p in pids.items()}; t = time.time() - t; out = {'seconds': round(t, 1), 'frames_drawn': buyer.ask('stats')['frames'] - frames}
    for k in pids:
        rows = []
        for tid, (name, cpu, vol, invol) in b[k][0].items():
            old = a[k][0].get(tid, (name, 0, 0, 0))
            rows.append({'tid': tid, 'name': name, 'cpu_ms': cpu - old[1], 'wakeups_per_s': (vol - old[2]) / t, 'preempted_per_s': (invol - old[3]) / t})
        rows.sort(key=lambda r: (-r['cpu_ms'], -r['wakeups_per_s']))
        out[k] = {'cpu_percent': sum(r['cpu_ms'] for r in rows) / t / 10, 'wakeups_per_s': sum(r['wakeups_per_s'] for r in rows),
                  'disk_write_bytes': b[k][1]['write_bytes'] - a[k][1]['write_bytes'], 'write_calls_bytes': b[k][1]['wchar'] - a[k][1]['wchar'],
                  'write_syscalls': b[k][1]['syscw'] - a[k][1]['syscw'], 'read_syscalls': b[k][1]['syscr'] - a[k][1]['syscr'], 'threads': rows[:8], 'thread_count': len(rows)}
    return out
def to_home(buyer, snap, seed, silent, wrap=()):
    restore(buyer, snap); fresh_seed(seed, silent)
    buyer.open(wrap=wrap); daemon = buyer.daemon_pid(); buyer.fill_login()
    r = buyer.act(click(id='loginButton'), [page('HomePage'), recent(counts_all[0])], daemon, timeout=120000 if silent else 45000)
    return daemon, r
def idle():
    seed, buyer, T, counts, snap = build_world(N)
    for variant in (('silent peer',) if MODE == 'idle-silent' else ('answering peer',)):
        for rep in range(3):
            try:
                daemon, _ = to_home(buyer, snap, seed, variant == 'silent peer')
                time.sleep(10)
                pids = {'neroshop': buyer.gui_pid(), 'neroshopd': daemon}
                buyer.ask('quiet')
                if variant == 'silent peer': time.sleep(20)
                o = idle_window(buyer, pids, 300); o.update(variant=variant, rep=rep)
                if variant == 'answering peer':
                    db = sqlite3.connect(seed.db(), timeout=30); o['records_the_peer_has_after'] = db.execute('SELECT COUNT(*) FROM mappings').fetchone()[0]; db.close()
                R['runs'].append(o)
                for k in pids: say(variant, rep, k, 'cpu %.2f%% wakeups %.0f/s disk %d' % (o[k]['cpu_percent'], o[k]['wakeups_per_s'], o[k]['disk_write_bytes']), [(t['name'], round(t['cpu_ms']), round(t['wakeups_per_s'])) for t in o[k]['threads'][:4]])
                buyer.shot(f'idle-{variant.split()[0]}-{rep}')
                if rep == 0:
                    for k, p in pids.items():
                        with perf(f'idle-{variant.split()[0]}-{k}', {k: p}): time.sleep(20)
            except Exception as e:
                traceback.print_exc(); R['errors'].append(f'{variant} {rep}: {e}')
            buyer.stop_all(); save()

# ------------------------------------------------------------------ memory
def rss(pid):
    d = dict(l.split(':', 1) for l in pathlib.Path(f'/proc/{pid}/status').read_text().splitlines())
    return {'rss_mb': int(d['VmRSS'].split()[0]) / 1024, 'peak_mb': int(d['VmHWM'].split()[0]) / 1024}
def browse(buyer, counts, daemon, gui, trace):
    def mark(what):
        m = {'at': what, 'gui': rss(gui), 'daemon': rss(daemon), 'depth': buyer.ev('depth', id='pageStack')}
        trace.append(m); say(what, 'gui %.0f MB daemon %.0f MB depth %s' % (m['gui']['rss_mb'], m['daemon']['rss_mb'], m['depth']))
    def A(do, until_, settle=300, timeout=240000):
        r = buyer.act(do, until_, daemon, timeout=timeout, settle=settle, busy=0.4)
        need(not r['error'], r['error']); return r
    mark('after login')
    buyer.type('', id='searchField'); time.sleep(2)
    A(click(id='searchButton'), [img(1), count(counts['all'])], 2000); mark('catalog loaded')
    for i in range(100):
        k = i % counts['all']
        A(ev(f'(function() {{ pageStack.pushPageWithProperties("qrc:/qml/pages/ProductPage.qml", {{"model": currentItem.model.get({k}), "starModel": []}}, 0); return 1 }})()'), [page('ProductPage')])
        A(ev('(function() { pageStack.goBack(); return 1 })()'), [page('CatalogPage')])
        if (i + 1) % 10 == 0: mark(f'{i + 1} products seen')
    buttons = ['neroshopLogoImageButton', 'messagesButton', 'cartButton', 'ordersButton', 'shopButton']
    for i in range(50):
        A(click(id=buttons[i % 5]), [], 500)
        if (i + 1) % 10 == 0: mark(f'{i + 1} page switches')
    buyer.ev('(function() { gc(); return 1 })()', id='pageStack'); time.sleep(10); mark('after gc and 10 s')
    A(ev('(function() { pageStack.pop(null, 0); return 1 })()'), [], 1000); buyer.ev('(function() { gc(); return 1 })()', id='pageStack'); time.sleep(10); mark('page stack emptied, gc')
def mem():
    seed, buyer, T, counts, snap = build_world(N)
    for rep in range(0 if N == 10000 else 3): # the three repeats at 10,000 are done; only heaptrack is left
        trace = []
        try:
            daemon, _ = to_home(buyer, snap, seed, True); time.sleep(5)
            browse(buyer, counts, daemon, buyer.gui_pid(), trace); buyer.shot(f'mem-{rep}')
        except Exception as e: traceback.print_exc(); R['errors'].append(f'mem {rep}: {e}')
        R['runs'].append(trace); buyer.stop_all(); save()
    try:
        ht = TMP / 'ht'; trace = []
        daemon, _ = to_home(buyer, snap, seed, True, wrap=('heaptrack', '-o', str(ht))); time.sleep(5)
        gui = until(lambda: buyer.pids('neroshop'), 30, 'gui under heaptrack')[0]
        browse(buyer, counts, daemon, gui, trace)
        os.kill(gui, signal.SIGTERM); time.sleep(5)
        until(lambda: buyer.app.poll() is not None, 300, 'heaptrack does not finish'); buyer.app = None
        data = next(TMP.glob('ht*'))
        r = sp.run(['heaptrack_print', '-f', str(data), '-p', '1', '-a', '1', '-l', '1', '-T', '0', '-n', '15', '-s', '6'], capture_output=True, text=True, timeout=900)
        (OUT / f'heaptrack-n{N}.txt').write_text(r.stdout[:600000] + r.stderr[-3000:])
    except Exception as e: traceback.print_exc(); R['errors'].append(f'heaptrack: {e}')
    buyer.stop_all(); save()

# ------------------------------------------------------------------ perf
class perf:
    """perf over the whole machine while the block runs; the report keeps the processes in pids (or neroshop*)"""
    def __init__(s, name, pids=None, freq=199): s.name, s.pids, s.freq = re.sub(r'\W+', '_', name), pids, freq
    def __enter__(s):
        s.data = TMP / f'{s.name}.data'
        s.p = sp.Popen(['perf', 'record', '-a', '-F', str(s.freq), '--call-graph', 'dwarf,16384', '-m', '64M', '-o', str(s.data)], stdout=sp.DEVNULL, stderr=open(OUT / 'perf.log', 'ab'))
        time.sleep(1.0)
    def __exit__(s, *a):
        s.p.send_signal(signal.SIGINT); s.p.wait(300)
        deferred.append(s)
    def analyze(s):
        try:
            sp.run([sys.executable, str(HERE / 'analyze.py'), str(s.data), str(OUT / 'prof' / f'n{N}-{s.name}'), str(APP)], check=True, timeout=600)
        except Exception as e: say('perf analysis failed', s.name, e)
        s.data.unlink(missing_ok=True); say('analyzed', s.name)
deferred = [] # perf recordings, analyzed after the last one
def analyze_all():
    def work():
        while True:
            try: one = deferred.pop(0)
            except IndexError: return
            one.analyze()
    workers = [threading.Thread(target=work) for _ in range(3)]
    for w in workers: w.start()
    for w in workers: w.join()
def profile():
    seed, buyer, T, counts, snap = build_world(N)
    restore(buyer, snap); fresh_seed(seed, True)
    with perf('00 startup'):
        buyer.open(); time.sleep(3)
    daemon = buyer.daemon_pid()
    R['runs'].append({'actions': actions(buyer, counts, daemon, perf, shots=True)})
    buyer.stop_all(); save(); analyze_all()

# ------------------------------------------------------------------ backend
SENDER = r'''
import json, socket, struct, sys, time, sqlite3
sys.path.insert(0, sys.argv[1]); from message_pb2 import DhtMessage
rows = json.load(open(sys.argv[2])); window = int(sys.argv[3]); limit = float(sys.argv[4])
onion = ('a' * 56).encode(); conn = socket.create_connection(('127.0.0.1', 50881), 10); conn.settimeout(120)
def frame(i, key, value):
    m = DhtMessage(); m.query.version, m.query.query, m.query.tid = '1.0', 'put', 'p%05d' % i
    m.query.args.update({'id': '0' * 64, 'key': key, 'value': value})
    d = m.SerializeToString(); return struct.pack('>I', 58 + len(d)) + onion + struct.pack('>H', 50881) + d
buf = b''
def reply():
    global buf
    while len(buf) < 4 or len(buf) < 4 + struct.unpack('>I', buf[:4])[0]:
        x = conn.recv(65536)
        if not x: raise OSError('closed')
        buf += x
    n = struct.unpack('>I', buf[:4])[0]; body = buf[62:4 + n]; buf = buf[4 + n:]
    m = DhtMessage(); m.ParseFromString(body); return m
began = time.time(); sent = done = errors = 0; at = {}; lat = []
try:
    while done < len(rows):
        while sent < len(rows) and sent - done < window and time.time() - began < limit:
            at['p%05d' % sent] = time.time(); conn.sendall(frame(sent, *rows[sent])); sent += 1
        if done >= sent: break
        m = reply()
        if not (m.HasField('response') or m.HasField('error')): continue
        done += 1; errors += m.HasField('error')
        t = (m.response.tid if m.HasField('response') else '')
        if t in at: lat.append((time.time() - at.pop(t)) * 1000)
except OSError as e: print(repr(e), file=sys.stderr)
seconds = time.time() - began; lat.sort()
print(json.dumps({'sent': sent, 'answered': done, 'errors': errors, 'seconds': seconds,
    'median_ms': lat[len(lat) // 2] if lat else None, 'p95_ms': lat[int(len(lat) * .95)] if lat else None,
    'first100_ms': sum(lat[:100]) / 100 if len(lat) >= 100 else None}))
'''
def cpu_of(pid): return sum(t[1] for t in threads(pid).values())
def backend():
    seed = seed_node()
    seller = Person('seller', ':12'); photo(seller); seller.start_daemon(); seller.holder(); seller.open(); seller.register()
    began = time.time(); made = 0
    with perf('publish 5 listings from the window', freq=199): t = time.time(); made += seller.ev(LIST % (9000, 9005)); R['publish_5_profiled_s'] = time.time() - t
    each = []
    for i in range(0, 300, 1):
        t = time.time(); made += seller.ev(LIST % (i, i + 1)); each.append((time.time() - t) * 1000)
        if i % 50 == 0: say('listed', made, round(time.time() - began))
        if time.time() - began > 480: break
    each.sort(); R['publish_one_from_window_ms'] = {'median': each[len(each) // 2], 'p95': each[int(len(each) * .95)], 'n': len(each)}
    R['publish_from_gui'] = {'listings': made, 'seconds': time.time() - began}; say(R['publish_from_gui']); save()
    time.sleep(5)
    rows = [(k, v) for k, v in sqlite3.connect(seller.db(), timeout=60).execute('SELECT key, value FROM hash_table') if '"listing"' in v and json.loads(v)['metadata'] == 'listing']
    (TMP / 'rows.json').write_text(json.dumps(rows[:1000])); say(len(rows), 'signed listings')
    seller.stop_all(); stop(seed.daemon)
    (TMP / 'sender.py').write_text(SENDER)
    # a node whose database already holds N listings: the copies are made the same way as for the window tests
    big = None
    if N:
        T = {}
        db = sqlite3.connect(seller.db(), timeout=60)
        key, value = rows[0]; listing = json.loads(value); T['listing'] = (key, listing, rows_of(db, key))
        for k, v in db.execute('SELECT key, value FROM hash_table'):
            if json.loads(v).get('metadata') == 'user': T['seller'] = (k, json.loads(v), rows_of(db, k))
        db.close()
        fake = {'metadata': 'product_rating', 'product_id': listing['id'], 'comments': 'ok', 'stars': 4}
        T['rating'] = ('', fake, [(listing['id'], '', 'product_rating')]); T['seller_rating'] = ('', {'metadata': 'seller_rating', 'comments': 'ok'}, [(listing['seller_id'], '', 'seller_rating')])
        pics = next(seller.cfg.glob(f'**/listings/{key}'))
        store = Person('store'); target = store.cfg / seller.db().relative_to(seller.cfg); target.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(seller.db()); dst = sqlite3.connect(target); src.backup(dst); dst.execute('DELETE FROM hash_table'); dst.execute('DELETE FROM mappings'); dst.commit(); src.close(); dst.close()
        local = store.cfg / pics.relative_to(seller.cfg).parent / '_template'; shutil.copytree(pics, local)
        R['data'] = copies(store, T, local, N); big = TMP / 'big.sqlite3'; shutil.copy(store.db(), big); say(R['data'])
    recv = Person('recv'); rel = seller.db().relative_to(seller.cfg)
    def one(window, limit, label, wrap=(), hook=None):
        shutil.rmtree(recv.cfg / 'datastore', ignore_errors=True); (recv.cfg / rel).parent.mkdir(parents=True, exist_ok=True)
        if big: shutil.copy(big, recv.cfg / rel)
        fresh_seed(seed, True); recv.start_daemon(wrap=wrap); recv.holder(); time.sleep(3)
        pid = recv.daemon_pid(); cpu = cpu_of(pid); before = io(pid)
        cm = hook or nohook(label)
        cm.__enter__()
        out = sp.run(recv.ns('python3', TMP / 'sender.py', APP / 'pb', TMP / 'rows.json', window, limit), capture_output=True, text=True, timeout=limit + 600)
        o = json.loads(out.stdout); o.update(label=label, daemon_cpu_s=(cpu_of(pid) - cpu) / 1000, disk_write_mb=(io(pid)['write_bytes'] - before['write_bytes']) / 1e6, write_syscalls=io(pid)['syscw'] - before['syscw'], rss=rss(pid))
        cm.__exit__(None, None, None)
        say(o, out.stderr[-500:])
        db = sqlite3.connect(recv.cfg / rel, timeout=30) # a put from a peer is kept in memory and in mappings, not in hash_table
        o['mapping_rows_after'] = db.execute('SELECT COUNT(*) FROM mappings').fetchone()[0]; db.close()
        R['runs'].append(o); say(o); save()
        if wrap: recv.release(); time.sleep(8)
        recv.release(); stop(recv.daemon, 30); recv.daemon = None
        return o
    limit = 100
    for rep in range(3): one(1, limit, f'one at a time, run {rep + 1}')
    for rep in range(3): one(64, limit, f'64 in flight, run {rep + 1}')
    one(1, 60, 'profiled, one at a time', hook=perf('backend one at a time', freq=199))
    one(64, 45, 'profiled, 64 in flight', hook=perf('backend 64 in flight', freq=199))
    try:
        one(1, 60, 'strace of sync calls', wrap=('strace', '-f', '-c', '-w', '-o', str(TMP / 'strace.txt'), '-e', 'trace=fsync,fdatasync,pwrite64,pread64,write,sendto'))
        (OUT / f'strace-n{N}.txt').write_text((TMP / 'strace.txt').read_text())
    except Exception as e: R['errors'].append(f'strace: {e}')
    analyze_all()

# ------------------------------------------------------------------ main against perf/verify-once: receiving
PEER = r'''
import json, os, random, socket, struct, sys, time
sys.path.insert(0, sys.argv[1]); from message_pb2 import DhtMessage
values = json.load(open(sys.argv[2])); window = int(sys.argv[3]); limit = float(sys.argv[4]); stopfile = sys.argv[5] if len(sys.argv) > 5 else None
onion = ('a' * 56).encode(); conn = socket.create_connection(('127.0.0.1', 50881), 30); conn.settimeout(300)
def frame(i):
    if stopfile: key, value = '%064x' % random.getrandbits(256), values[i % len(values)][1] # a new key, so the record is checked again
    else: key, value = values[i]
    m = DhtMessage(); m.query.version, m.query.query, m.query.tid = '1.0', 'put', 'p%07d' % i
    m.query.args.update({'id': '0' * 64, 'key': key, 'value': value})
    d = m.SerializeToString(); return struct.pack('>I', 58 + len(d)) + onion + struct.pack('>H', 50881) + d
buf = b''
def reply():
    global buf
    while len(buf) < 4 or len(buf) < 4 + struct.unpack('>I', buf[:4])[0]:
        x = conn.recv(65536)
        if not x: raise OSError('closed')
        buf += x
    n = struct.unpack('>I', buf[:4])[0]; body = buf[62:4 + n]; buf = buf[4 + n:]
    m = DhtMessage(); m.ParseFromString(body); return m
total = 10**7 if stopfile else len(values)
began = time.time(); sent = done = errors = 0; at = {}; lat = []; first = None; broken = None
try:
    while True:
        while sent < total and sent - done < window and time.time() - began < limit and not (stopfile and os.path.exists(stopfile)):
            at['p%07d' % sent] = time.time(); conn.sendall(frame(sent)); sent += 1
        if done >= sent: break
        m = reply()
        if not (m.HasField('response') or m.HasField('error')): continue
        done += 1; errors += m.HasField('error')
        t = m.response.tid if m.HasField('response') else ''
        if t in at:
            ms = (time.time() - at.pop(t)) * 1000
            if t == 'p0000000': first = ms
            else: lat.append(ms)
except OSError as e: broken = repr(e)
seconds = time.time() - began; lat.sort()
print(json.dumps({'sent': sent, 'answered': done, 'errors': errors, 'broken': broken, 'seconds': seconds, 'per_s': done / seconds, 'first_ms': first,
    'median_ms': lat[len(lat) // 2] if lat else None, 'p95_ms': lat[int(len(lat) * .95)] if lat else None, 'max_ms': lat[-1] if lat else None}))
'''
def cpu_s(pid): # all threads, the ones that ended included
    f = pathlib.Path(f'/proc/{pid}/stat').read_text(); p = f[f.rindex(')') + 2:].split()
    return (int(p[11]) + int(p[12])) / os.sysconf('SC_CLK_TCK')
def verify_times(person):
    """ms of every Node::verify call of this person's daemons since the last call of this function, and the lock waits"""
    f = person.home / 'root/verify-ms.txt'
    rows = [[float(x) for x in l.split()] for l in f.read_text().splitlines()] if f.exists() else []
    f.unlink(missing_ok=True)
    def stats(v):
        v = sorted(v)
        return {'median': v[len(v) // 2], 'p95': v[int(len(v) * .95)], 'p99': v[int(len(v) * .99)], 'max': v[-1], 'over_1s': sum(x > 1000 for x in v), 'over_5s': sum(x > 5000 for x in v)} if v else None
    return {'calls': len(rows), 'first_ms': rows[0][0] if rows else None, 'total_ms': stats([r[0] for r in rows]), 'lock_wait_ms': stats([r[1] for r in rows])}
def recv():
    (TMP / 'peer.py').write_text(PEER)
    seed = seed_node()
    seller = Person('seller', ':12'); photo(seller); seller.start_daemon(); seller.holder(); seller.open(); seller.register()
    began = time.time(); made = 0
    while made < 1000 and time.time() - began < 1500:
        made += seller.ev(LIST % (made, made + 10))
        if made % 100 == 0: say('listed', made, round(time.time() - began))
    R['publish_from_window_with_the_new_daemon'] = {'listings': made, 'seconds': time.time() - began}
    time.sleep(5)
    rows = [(k, v) for k, v in sqlite3.connect(seller.db(), timeout=60).execute('SELECT key, value FROM hash_table') if '"listing"' in v and json.loads(v)['metadata'] == 'listing'][:1000]
    need(len(rows) >= 200, f'only {len(rows)} signed listings')
    (OUT / 'rows.json').write_text(json.dumps(rows)); say(len(rows), 'signed listings'); save()
    seller.stop_all(); stop(seed.daemon)
    changed = []
    for i, (k, v) in enumerate(rows[:50]):
        o = json.loads(v); o['price'] = o['price'] + 1; changed.append(('%064x' % (i + 1), json.dumps(o, separators=(',', ':'))))
    (TMP / 'changed.json').write_text(json.dumps(changed))
    (TMP / 'valid.json').write_text(json.dumps(rows))
    node = Person('recv')
    def one(build, window, limit, label, file='valid.json'):
        node.build = build; shutil.rmtree(node.cfg / 'datastore', ignore_errors=True); (node.cfg / 'datastore').mkdir(parents=True)
        fresh_seed(seed, True); node.start_daemon(); node.holder(); time.sleep(3)
        pid = node.daemon_pid(); before = rss(pid); cpu = cpu_s(pid); w = io(pid)['write_bytes']
        out = sp.run(node.ns('python3', TMP / 'peer.py', APP / 'pb', TMP / file, window, limit), capture_output=True, text=True, timeout=limit + 900)
        need(out.returncode == 0, out.stderr[-600:]); o = json.loads(out.stdout)
        o.update(build=build, window=window, label=label, daemon_cpu_s=cpu_s(pid) - cpu, rss_before_mb=before['rss_mb'], rss_after_mb=rss(pid)['rss_mb'], rss_peak_mb=rss(pid)['peak_mb'], disk_write_mb=(io(pid)['write_bytes'] - w) / 1e6)
        o['cpu_ms_per_record'] = o['daemon_cpu_s'] * 1000 / max(1, o['answered'])
        o['verify'] = verify_times(node)
        say(o); R['runs'].append(o); save()
        node.release(); stop(node.daemon, 30); node.daemon = None
    for rep in range(3):
        for window in (1, 64):
            for build in (('main', 'new') if rep % 2 == 0 else ('new', 'main')):
                try: one(build, window, 100 if build == 'main' else 1200, f'valid, run {rep + 1}')
                except Exception as e: traceback.print_exc(); R['errors'].append(f'{build} {window} {rep}: {e}'); node.release(); stop(node.daemon, 10)
    for build in ('main', 'new'):
        try: one(build, 1, 200, 'changed price', 'changed.json')
        except Exception as e: traceback.print_exc(); R['errors'].append(f'changed {build}: {e}')

# ------------------------------------------------------------------ the window while the daemon receives
def recvgui():
    (TMP / 'peer.py').write_text(PEER)
    shutil.copy(pathlib.Path('rows.json').resolve(), TMP / 'valid.json')
    seed, buyer, T, counts, snap = build_world(N)
    number = 0
    for rep in range(3):
        for build in (('new', 'main') if rep % 2 == 0 else ('main', 'new')):
            for load in ('idle', 'receiving'):
                sender = None; flag = TMP / 'stop-sending'; flag.unlink(missing_ok=True)
                run = {'build': build, 'load': load, 'rep': rep, 'search': [], 'open product': [], 'home': [], 'publish_ms': [], 'add_to_cart_ms': []}
                try:
                    buyer.build = build; (buyer.home / 'root/neroshopd').unlink(missing_ok=True)
                    daemon, r = to_home(buyer, snap, seed, True); time.sleep(5); verify_times(buyer)
                    if load == 'receiving':
                        sender = sp.Popen(buyer.ns('python3', TMP / 'peer.py', APP / 'pb', TMP / 'valid.json', 64, 900, flag), stdout=sp.PIPE, stderr=sp.PIPE, text=True)
                        time.sleep(5); cpu = cpu_s(daemon); t = time.time()
                    for i in range(5):
                        def A(name, do, until_):
                            r = buyer.act(do, until_, 0, timeout=120000)
                            need(r['all_met'] and not r['error'], f'{name}: {r}')
                            run[name].append({'first_ms': r['first_frame_ms'], 'content_ms': max([r['first_frame_ms'], *r['conds'].values()]), 'stall_ms': r['stall_max_ms']})
                        buyer.type('mug', id='searchField'); time.sleep(2)
                        A('search', click(id='searchButton'), [img(1), count(min(counts['mug'], 1000))])
                        A('open product', click(id='productImage', nth=0), [page('ProductPage')])
                        t0 = time.time()
                        buyer.ev('(function() { User.addToCart(currentItem.model.key, 1); return 1 })()', id='pageStack')
                        run['add_to_cart_ms'].append((time.time() - t0) * 1000)
                        buyer.type('', id='searchField'); time.sleep(1)
                        A('home', click(id='neroshopLogoImageButton'), [page('HomePage'), recent(N)])
                        t0 = time.time(); number += 1
                        need(buyer.ev(LIST % (20000 + number, 20001 + number)) == 1, 'not published')
                        run['publish_ms'].append((time.time() - t0) * 1000)
                    if sender:
                        need(sender.poll() is None, 'the sender ended early: ' + (sender.stderr.read()[-500:] if sender.poll() is not None else ''))
                        run['daemon_cores'] = (cpu_s(daemon) - cpu) / (time.time() - t)
                        flag.touch(); out, err = sender.communicate(timeout=600); run['sender'] = json.loads(out)
                        run['daemon_rss'] = rss(daemon)
                    run['verify'] = verify_times(buyer)
                    if rep == 0: buyer.shot(f'gui-{build}-{load}')
                except Exception as e:
                    traceback.print_exc(); R['errors'].append(f'{build} {load} {rep}: {e}')
                    try: buyer.shot(f'FAILED-{build}-{load}-{rep}')
                    except Exception: pass
                if sender and sender.poll() is None: sender.kill()
                med = lambda k, f: statistics.median([x[f] for x in run[k]]) if run[k] else None
                say(build, load, rep, {k: (med(k, 'content_ms'), med(k, 'stall_ms')) for k in ('search', 'open product', 'home')}, 'publish', run['publish_ms'], 'cart', run['add_to_cart_ms'], run.get('verify'), run.get('sender'))
                R['runs'].append(run); buyer.stop_all(); save()

try:
    {'recv': recv, 'recvgui': recvgui, 'ui': ui, 'idle-silent': idle, 'idle-peer': idle, 'mem': mem, 'profile': profile, 'backend': backend}[MODE]()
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
