#!/usr/bin/env python3
"""Catalog pages (CatalogPage.qml, PaginationBar.qml), clicked through a real neroshop window:
lab.py MODE APP_DIR OUT_DIR (root, Linux, throw-away machine). MODE paging = this branch, main = heading on main.

One person "shop" has a network namespace, a home directory, a screen, neroshopd and neroshop. A second neroshopd is
the only bootstrap node: its onion address replaces the public one in the programs, so nobody reaches the public network.
The programs are otherwise unchanged; driver.cpp (LD_PRELOAD) clicks them. SIMULATED: Tor (./faketor), the price
service (./rates.py). SHORTCUTS: the listings are made with QML expressions (the calls of the Submit button), some
state is read with QML expressions, and ./hold.py sits in front of the IPC port so that one listing can arrive late."""
import base64, datetime, json, os, pathlib, pty, re, secrets, signal, socket, sqlite3, subprocess as sp, sys, threading, time, traceback

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, APP, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, NET = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), pathlib.Path('/srv/net')
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
R = {'mode': MODE, 'steps': [], 'passed': [], 'failed': []}
running, shots, seed_onion, people_seen = [], [0], [''], []
for d in (OUT / 'shots', LOOP, ROOT, NET): d.mkdir(parents=True, exist_ok=True)

def say(*a): print(datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)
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

def rates(on):
    f = NET / 'rates.on'
    if on: f.touch()
    else: f.unlink(missing_ok=True)

class Person:
    def __init__(s, name, screen=None):
        s.name, s.screen, s.sock, s.app, s.daemon, s.words, s.ipc = name, screen, None, None, None, None, None
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        (s.home / 'root/pics').mkdir(); s.log = OUT / f'{name}-daemon.log'; s.log.touch(); s.mark = 0
        sp.run(['ip', 'netns', 'add', name], check=True); sp.run(['ip', '-n', name, 'link', 'set', 'lo', 'up'], check=True)
        if screen:
            people_seen.append(s)
            subprocess_rule = ['iptables', '-t', 'nat', '-A', 'OUTPUT', '-p', 'tcp', '-d', '127.0.0.1', '--dport', '50880',
                               '-m', 'mark', '!', '--mark', '1', '-j', 'REDIRECT', '--to-ports', '50999']
            start(s.ns(sys.executable, HERE / 'hold.py', NET / 'hold'), 'hold.log'); sp.run(s.ns(*subprocess_rule), check=True)
            start(s.ns(sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on'), 'rates.log')
            start(['Xvfb', screen, '-screen', '0', '1200x1000x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text('{}')
            s.conf()
    def conf(s, **catalog):
        """neroshop.conf as the settings window writes it; no public Monero node"""
        text = '[monero]\ndaemon\\auto_sync=false\n'
        if catalog: text += '[catalog]\n' + ''.join(f'{k}={str(v).lower()}\n' for k, v in catalog.items())
        (s.cfg / 'neroshop.conf').write_text(text)
    def ns(s, *c): return ['ip', 'netns', 'exec', s.name] + [str(x) for x in c]
    def cmd(s, *c): return s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && mount --bind {NET}/hosts /etc/hosts && cd /home/root && exec "$@"', 'sh', *c)
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(APP), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def program(s, name):
        """a copy of the program in which the public bootstrap address is our own seed"""
        data = (APP / name).read_bytes(); n = data.count(PUBLIC_ONION); need(n or name == 'neroshop', 'no bootstrap address in ' + name)
        f = s.home / name
        if not f.exists():
            f.write_bytes(data.replace(PUBLIC_ONION, seed_onion[0].encode())); f.chmod(0o755)
        return f'/home/{name}'
    def text(s):
        with open(s.log, 'rb') as f: f.seek(s.mark); return re.sub(r'\x1b\[[0-9;]*m', '', f.read().decode(errors='replace'))
    def listens(s, port): return f':{port} ' in sp.run(s.ns('ss', '-Hltn'), capture_output=True, text=True).stdout
    def start_daemon(s):
        s.mark = s.log.stat().st_size; m, f = pty.openpty(); program = s.program('neroshopd')
        s.daemon = sp.Popen(s.cmd(program), stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, env={**os.environ, **s.env()}, start_new_session=True)
        running.append(s.daemon); os.close(f)
        def copy():
            buf = b''
            with open(s.log, 'ab', buffering=0) as o:
                while True:
                    try: b = os.read(m, 65536)
                    except OSError: return
                    if not b: return
                    *lines, buf = (buf + b).split(b'\n')
                    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S').encode()
                    for l in lines: o.write(stamp + b' ' + re.sub(rb'[A-Za-z0-9~+/=-]{300,}', b'<long>', l.rstrip(b'\r')) + b'\n')
        threading.Thread(target=copy, daemon=True).start()
        def up():
            need(s.daemon.poll() is None, f'{s.name}: neroshopd exited: {s.text()[-800:]}')
            return '.onion' in s.text() and s.listens(50881) and (not s.screen or s.listens(50880))
        until(up, 180, f'{s.name}: neroshopd does not start')
        if s.screen: until(lambda: f'RECEIVED from {seed_onion[0]}' in s.text(), 300, f'{s.name}: the seed does not answer', 2)
    def signal_daemon(s, sig): os.killpg(s.daemon.pid, sig)
    def holder(s):
        """a local IPC connection; neroshopd lives as long as somebody is connected"""
        s.ipc = sp.Popen(s.ns('python3', HERE / 'ipc.py', APP / 'pb'), stdin=sp.PIPE, stdout=sp.PIPE, text=True, start_new_session=True)
        running.append(s.ipc); need('error' not in s.call('hold'), 'no IPC')
    def release(s):
        if s.ipc: s.ipc.stdin.close(); s.ipc.wait(30); s.ipc = None
    def call(s, do, **q):
        s.ipc.stdin.write(json.dumps({'do': do, **q}) + '\n'); s.ipc.stdin.flush(); return json.loads(s.ipc.stdout.readline())
    def open(s):
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True); program = s.program('neroshop')
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so', f'CLICK_SOCKET={path}', program), f'{s.name}-gui.log',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
        def join():
            need(s.app.poll() is None, f'{s.name}: neroshop exited with {s.app.returncode}')
            try: s.sock = socket.socket(socket.AF_UNIX); s.sock.settimeout(240); s.sock.connect(str(path)); return True
            except OSError: return None
        until(join, 90, f'{s.name}: window did not open'); s.buf = b''
        s.wait(id='newUserButton')
    def close_window(s):
        if s.app: s.sock.close(); stop(s.app); s.app = None
    def restart_window(s):
        """a new window, the same neroshopd (the holder keeps it running)"""
        if not s.ipc: s.holder()
        s.close_window(); time.sleep(1); s.open(); s.login()
    def stop_daemon(s):
        s.close_window(); s.release()
        if s.daemon:
            s.signal_daemon(signal.SIGCONT)
            try: s.daemon.wait(90)
            except sp.TimeoutExpired: stop(s.daemon)
            s.daemon = None
    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def ev(s, expr, **q):
        r = s.ask('eval', expr=expr, **q); need(r.get('ok'), f'{s.name}: eval {expr} {q}: {r}'); return r.get('value')
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 0))
    def has(s, part): return any(part in t for t in s.texts())
    def wait(s, sec=60, enabled=False, **q): return until(lambda: [f for f in s.find(**q) if f['enabled'] or not enabled], sec, f'{s.name}: {q} not on the screen', 0.3)
    def reveal(s, **q):
        for _ in range(80):
            f = s.wait(**q)[q.get('nth', 0)]
            if f['whole'] and f['shown']:
                time.sleep(0.25); g = s.wait(**q)[q.get('nth', 0)]
                if g['y'] == f['y']: return g
                continue
            s.ask('wheel', x=185, y=400, delta=-120 if f['y'] > 380 else 120, **q); time.sleep(0.15)
        raise RuntimeError(f'{s.name}: cannot scroll to {q}')
    def click(s, sec=60, **q):
        s.wait(sec, enabled=True, **q); s.reveal(**q); r = s.ask('click', **q)
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.5)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok'), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def field(s, id): return s.wait(id=id)[0]['text']
    def shot(s, what):
        shots[0] += 1; name = f'{MODE}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.8); note('shot ' + what)
        sp.run(['import', '-display', s.screen, '-window', 'root', str(OUT / 'shots' / name)], check=True, timeout=120)
        say(f'{s.name}: shot {what}'); R['steps'].append({'who': s.name, 'what': what, 'shot': name})
    def register(s):
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
        s.click(id='registerButton'); s.wait(120, id='walletButton'); time.sleep(3)
    def login(s):
        s.click(id='restoreFromSeedButton'); s.type(s.words, id='seedInput'); s.type('1', id='walletRestoreHeightField')
        s.click(id='loginButton'); s.wait(180, id='searchField')
        s.ask('resize', w=1200, h=1000)
        time.sleep(3)
    # --- selling
    def new_item(s):
        s.click(id='shopButton'); s.click(text='Inventory', type='Button'); s.click(id='addProductButton'); s.wait(id='productNameField')
    def pick(s, box, value):
        """a combo box by its own list: open it and click the entry"""
        s.click(id=box); time.sleep(0.6); found = s.find(text=value); need(found, 'no entry ' + value)
        need(s.ask('click', text=value, nth=len(found) - 1).get('ok'), 'click ' + value); time.sleep(0.6)
    def fill(s, name, price, currency='XMR', nsfw=False, category=None):
        s.type(name, id='productNameField'); s.pick('currencyBox', currency)
        s.type(price, id='productPriceField'); s.type('5', id='productQuantityField')
        s.type('For testing: ' + name, id='productDescriptionEdit')
        if nsfw: s.click(id='nsfwBox'); need(s.find(id='nsfwBox')[0]['checked'], 'NSFW not switched on')
        if category: # shim: the list is too long to scroll with the driver
            s.ev(f'currentIndex = find("{category}")', id='productCategoryBox'); s.ev('activated(currentIndex)', id='productCategoryBox')
        f = s.reveal(id='chooseFileButton')
        for _ in range(10):
            f = s.find(id='chooseFileButton')[0]
            if f['y'] < f['window_h'] - 220: break
            s.ask('wheel', x=185, y=400, delta=-120, id='chooseFileButton'); time.sleep(0.6)
        need(s.ask('click', id='chooseFileButton', nth=0).get('ok'), 'choose file'); time.sleep(1)
        r = s.ask('file', value='/home/root/pics/p.png'); need(r.get('ok'), f'file dialog: {r}'); time.sleep(1.5)
        until(lambda: s.find(id='chooseFileButton')[0]['enabled'], 60, 'photo not prepared', 0.5)
        option = next(t for t in ('Finalize', 'Multisig', 'Escrow') if s.find(text=t, type='CheckBox'))
        for t in (option, 'Monero', 'Shipping', 'Standard'):
            if not s.reveal(text=t, type='CheckBox').get('checked'): s.click(text=t, type='CheckBox')
    def publish(s): s.click(id='listProductButton')
    def closed(s): until(lambda: not s.find(id='productNameField'), 90, 'the item window did not close: ' + str(s.texts())[:600]); time.sleep(1.5)
    def sell(s, name, price, **kw):
        s.new_item(); s.fill(name, price, **kw); s.publish(); s.closed(); say(s.name, 'listed', name)
    def dismiss(s, message):
        """the message box says `message`; close it"""
        until(lambda: s.has(message), 60, f'no message "{message}": {s.texts()[-12:]}')
    def ok_box(s): s.click(id='titleBarCloseButton'); time.sleep(0.5)
    # --- data of the programs, read only
    def records(s, metadata):
        out = {}
        for path in s.home.glob('**/data.sqlite3'):
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
            for key, value in db.execute('SELECT key, value FROM hash_table'):
                try: v = json.loads(value)
                except (ValueError, TypeError): continue
                if isinstance(v, dict) and v.get('metadata') == metadata: out[key] = v
            db.close()
        return out
    def listings(s): return {v['product']['name']: (k, v) for k, v in s.records('listing').items()}
    def cart_rows(s):
        rows = []
        for path in s.home.glob('root/**/*'):
            if not path.is_file() or path.read_bytes()[:15] != b'SQLite format 3': continue
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'cart_item'").fetchone():
                rows += db.execute('SELECT listing_key, quantity FROM cart_item').fetchall()
            db.close()
        return rows
    # --- looking
    def search(s, word, count, sec=240):
        def go():
            s.type(word, id='searchField'); s.ask('click', id='searchButton')
            end = time.time() + 8
            while time.time() < end:
                if s.has(f'(Results: {count})'): return True
                time.sleep(0.5)
        until(go, sec, f'{count} results for {word}: {s.texts()[:8]}'); time.sleep(1)
    def open_product(s, word):
        s.search(word, 1); s.click(id='productImage', nth=0); s.wait(text='Add to cart'); time.sleep(1.5)
    def order_of(s, names):
        """the names of the catalog grid, row by row as painted"""
        found = [f for f in s.find(id='productNameText') if f['text'] in names]
        return [f['text'] for f in sorted(found, key=lambda f: (round(f['y']), f['x']))]

# ---------------------------------------------------------------- catalog pages
TOTAL = 61
ONLY = set()
warned = [0]
def note(label):
    """says after which step new TypeErrors are in the window's log"""
    f = OUT / 'shop-gui.log'
    lines = f.read_text(errors='replace').splitlines() if f.exists() else []
    new = [l for l in lines[warned[0]:] if 'TypeError' in l]; warned[0] = len(lines)
    if new: R.setdefault('warnings after', []).append(f'{label}: {len(new)}'); say('WARNINGS after', label, len(new))
KEY_TAB, KEY_BACKTAB, KEY_RETURN, KEY_ENTER, KEY_SPACE = 0x01000001, 0x01000002, 0x01000004, 0x01000005, 0x20
CAT_A, CAT_B = 1, 2  # items 1..30 are in category 1, items 31..61 in category 2

def check(name, f, shop):
    """one point of the list; a failure is recorded with a picture, the window is restarted and the next one still runs"""
    if ONLY and name[:2] not in ONLY: return
    say('=== ', name)
    try:
        if name[:2] not in ('00', '14', '15'): # every point begins on a new catalog page, page 1 of the grid
            fresh(shop, 'paging', TOTAL); by_name(shop); show(shop, 'Grid'); expect(shop, 1, 3, TOTAL)
        note('start of ' + name)
        R[name] = f(); R['passed'].append(name); say('PASSED', name, R[name])
        note('end of ' + name)
    except Exception as e:
        R['failed'].append([name, str(e)[:900]]); say('FAILED', name, e); traceback.print_exc()
        try:
            shop.shot('FAILED-' + name.split()[0]); say('screen:', [x[:120] for x in shop.texts()][:60])
            (NET / 'hold').unlink(missing_ok=True); shop.restart_window()
        except Exception as x: say('no restart', x)
    save()
def save(): (OUT / 'result.json').write_text(json.dumps(R, indent=1, default=str))

def nm(i): return f'Paging item {i:02}'
def span(a, b): return [nm(i) for i in range(a, b + 1)]
def heading(p, n, t): return f'Page {p} of {n} (Results: {t})'

def prepare():
    (NET / 'hosts').write_text('127.0.0.1 localhost\n127.0.0.1 api.coinmarketcap.com\n')
    sp.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=api.coinmarketcap.com',
            '-addext', 'subjectAltName=DNS:api.coinmarketcap.com', '-keyout', str(NET / 'key.pem'), '-out', str(NET / 'cert.pem')], check=True, capture_output=True)
    pathlib.Path('/usr/local/share/ca-certificates/paging.crt').write_bytes((NET / 'cert.pem').read_bytes())
    sp.run(['update-ca-certificates'], check=True, capture_output=True)
    start([sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on', LOOP / 'api.coinmarketca-443'], 'rates.log')

def setup():
    prepare()
    seed = Person('seed'); hs = seed.cfg / 'tor/hidden_service'; hs.parent.mkdir(parents=True, exist_ok=True); hs.mkdir(mode=0o700)
    (hs / 'hostname').write_text(base64.b32encode(os.urandom(35)).decode().lower() + '.onion\n')
    seed_onion[0] = (hs / 'hostname').read_text().strip(); need(len(seed_onion[0]) == len(PUBLIC_ONION), 'onion length')
    seed.start_daemon(); say('seed node runs')
    shop = Person('shop', ':11')
    pics = shop.home / 'root/pics'
    for i in range(1, TOTAL + 1):
        sp.run(['convert', '-size', '200x200', 'xc:steelblue', '-fill', 'white', '-font', 'DejaVu-Sans-Bold', '-pointsize', '110',
                '-gravity', 'center', '-annotate', '0', f'{i:02}', str(pics / f'p{i:02}.png')], check=True)
    shop.start_daemon(); shop.holder(); shop.open(); shop.register()
    shop.ask('resize', w=1200, h=1000); time.sleep(1); rates(True)
    stock(shop)
    return shop

def stock(shop):
    """TOTAL listings through the same calls that the Submit button makes (ProductDialog.qml), without the form"""
    for i in range(1, TOTAL + 1):
        tags = [t for t, on in (('wfortynine', i <= 49), ('wspill', i <= 25), ('wexact', i <= 24), ('wsolo', i == 1), ('nsfw', i > 56)) if on]
        key = shop.ev(f"""(function() {{ var p = '/home/root/pics/p{i:02}.png'; var image = Backend.uploadImageToObject(p, 0);
            var key = User.listProduct('{nm(i)}', 'For testing', 0, [], '', {CAT_A if i <= 30 else CAT_B}, [], {json.dumps(tags)}, [image],
                5, {i / 1000}, 'XMR', 'New', '', 0, [0], [2], [0], [0], [], []);
            Backend.saveProductThumbnail(p, key); Backend.saveProductImage(p, key); return key }})()""", id='searchField')
        need(isinstance(key, str) and len(key) == 64, f'item {i} not listed: {key!r}')
        if i % 10 == 0: say(i, 'listed')
    need(len(shop.listings()) == TOTAL, f'{len(shop.listings())} listings in the database')

# --- reading the window
def title(s): return s.wait(id='pageResultsDisplay')[0]['text']
def view(s): return 'listView' if s.ev('settingsDialog.catalogViewBox.currentIndex', id='pageResultsDisplay') == 1 else 'gridView'
def names(s, v=None):
    """the names that the model of a view holds, in order"""
    return json.loads(s.ev(f'(function() {{ var m = {v or view(s)}.model, o = []; for (var i = 0; i < m.rowCount(); i++) o.push(m.data(m.index(i, 0), 257).product_name); return JSON.stringify(o) }})()', id='pageResultsDisplay'))
def painted(s):
    """the names of the thumbnails that are painted on the screen, row by row"""
    by_key = {k: name for name, (k, v) in s.listings().items()}
    found = [f for f in s.find(type='Image') if f.get('source', '').startswith('image://listing') and f['shown'] and f['w'] > 100]
    return [by_key.get(re.search(r'id=([0-9a-f]+)', f['source'])[1]) for f in sorted(found, key=lambda f: (round(f['y']), f['x']))]
def bar(s):
    f = {i: s.wait(id=i)[0] for i in ('backButton', 'currentPageTextField', 'forwardButton')}
    return {'field': f['currentPageTextField']['text'], 'previous': f['backButton']['enabled'], 'input': f['currentPageTextField']['enabled'], 'next': f['forwardButton']['enabled']}
def expect(s, p, n, t, items=None, sec=30):
    want = {'title': heading(p, n, t), 'field': str(p), 'previous': p > 1, 'input': n > 0, 'next': p < n}
    def now():
        got = {'title': title(s), **bar(s)}
        if items is not None: got['items'] = names(s)
        return got
    if items is not None: want['items'] = items
    end = time.time() + sec
    while True:
        got = now()
        if got == want: break
        need(time.time() < end, f'expected {want}, got {got}'); time.sleep(0.5)
    time.sleep(0.5)
    if items: need(painted(s)[:1] == items[:1] or offset(s) > 1, f'first painted {painted(s)[:3]}, expected {items[0]}')
    return got['title']

# --- doing things
def nsfw_switch(s):
    s.click(id='settingsButton'); time.sleep(1)
    for tab in [f['text'] for f in s.find(type='TabButton')]:
        s.ask('click', type='TabButton', text=tab); time.sleep(0.6)
        if s.find(id='hideNsfwProductsSwitch'): break
    for _ in range(60): # the list of the dialog scrolls, not the page behind it
        found = s.find(id='hideNsfwProductsSwitch')
        if found and found[0]['whole'] and found[0]['y'] < 700: break
        s.ask('wheel', x=600, y=500, delta=-120, id='hideNsfwProductsSwitch'); time.sleep(0.3)
    time.sleep(0.8); s.shot('10-settings-switch'); s.click(id='hideNsfwProductsSwitch'); on = s.find(id='hideNsfwProductsSwitch')[0]['checked']
    s.click(id='closeButton'); time.sleep(2); return on
def top_left(s):
    """which of the thumbnails is the first one on the screen"""
    found = s.wait(id='productImage')
    return min((i for i, f in enumerate(found) if f['shown']), key=lambda i: (round(found[i]['y']), found[i]['x']))
def next_page(s): s.click(id='forwardButton')
def prev_page(s): s.click(id='backButton', type='Button')
def key(s, k):
    r = s.ask('key', key=k, id='pageResultsDisplay'); need(r.get('ok'), f'key {k}: {r}'); time.sleep(0.4)
def focused(s):
    for i in ('searchField', 'sortBox', 'backButton', 'currentPageTextField', 'forwardButton'):
        if s.ask('eval', expr='activeFocus', id=i).get('value') is True: return i
    return ''
def go_home(s): s.click(id='neroshopLogoImageButton'); s.wait(id='categoryThumbnail'); time.sleep(1.5)
def fresh(s, word, total):
    """from Home, so that a new catalog page is made"""
    go_home(s); s.search(word, total)
def by_name(s):
    s.pick('sortBox', 'Name - A to Z'); time.sleep(0.5)
def goto(s, p):
    s.type(str(p), id='currentPageTextField'); key(s, KEY_RETURN)
def show(s, which):
    s.click(text=f'{which} view', type='Button'); time.sleep(1)
def offset(s): return s.ev(f'{view(s)}.contentY - {view(s)}.originY', id='pageResultsDisplay')
def to_bottom(s):
    for _ in range(60):
        if s.ev(f'{view(s)}.atYEnd', id='pageResultsDisplay'): break
        s.ask('wheel', x=500, y=400, delta=-1200, id='pageResultsDisplay'); time.sleep(0.3)
    time.sleep(1.5); need(s.ev(f'{view(s)}.atYEnd', id='pageResultsDisplay') and offset(s) > 100, f'cannot scroll to the bottom: {offset(s)}')

def paging():
    shop = setup()
    s = shop
    s.search('paging', TOTAL, sec=400); by_name(s)

    def c_title():
        out = {}
        for v in ('Grid', 'List'):
            show(s, v); goto(s, 1)
            for p, items in ((1, span(1, 24)), (2, span(25, 48)), (3, span(49, 61))):
                if p > 1: next_page(s)
                out[f'{v} {p}'] = expect(s, p, 3, TOTAL, items); s.shot(f'01-{v.lower()}-page{p}-top')
                to_bottom(s); need(painted(s)[-1] == items[-1], f'last painted {painted(s)[-3:]}, expected {items[-1]}'); s.shot(f'01-{v.lower()}-page{p}-bottom')
            prev_page(s); expect(s, 2, 3, TOTAL, span(25, 48)); prev_page(s); expect(s, 1, 3, TOTAL, span(1, 24))
        show(s, 'Grid'); return out
    check('01 heading, first and last page, previous and next', c_title, s)

    def c_input():
        out = {}
        for label, value, page in (('normal', '3', 3), ('one', '1', 1), ('zero', '0', 1), ('too big', '999', 3), ('400 nines', '9' * 400, 3), ('minus', '-1', 2),
                                   ('decimal', '1.5', 2), ('letters', 'abc', 2), ('space', ' ', 2), ('empty', '', 2)):
            goto(s, 2); expect(s, 2, 3, TOTAL)
            if len(value) > 20: need(s.ask('paste', value=value, id='currentPageTextField').get('ok'), 'paste')
            else: s.type(value, id='currentPageTextField')
            typed = bar(s)['field']; need(typed == value, f'typed {value[:20]!r}, field has {typed[:20]!r}')
            key(s, KEY_RETURN); expect(s, page, 3, TOTAL); out[label] = f'{value[:12]!r} -> page {page}'; s.shot('02-input-' + label.replace(' ', '-'))
        goto(s, 2); s.type('3', id='currentPageTextField'); key(s, KEY_TAB); expect(s, 3, 3, TOTAL, span(49, 61)); out['Tab commits'] = True
        s.type('1', id='currentPageTextField'); key(s, KEY_ENTER); expect(s, 1, 3, TOTAL, span(1, 24)); out['keypad Enter commits'] = True
        return out
    check('02 page number input', c_input, s)

    def c_views():
        show(s, 'Grid'); goto(s, 2); expect(s, 2, 3, TOTAL, span(25, 48)); s.shot('03-grid-page2')
        show(s, 'List'); expect(s, 2, 3, TOTAL, span(25, 48)); need(painted(s)[0] == nm(25), painted(s)); s.shot('03-list-page2')
        next_page(s); expect(s, 3, 3, TOTAL, span(49, 61))
        show(s, 'Grid'); expect(s, 3, 3, TOTAL, span(49, 61)); need(painted(s)[0] == nm(49), painted(s)); s.shot('03-grid-page3-after-list')
        prev_page(s); show(s, 'List'); expect(s, 2, 3, TOTAL, span(25, 48)); show(s, 'Grid'); return True
    check('03 grid and list show the same page', c_views, s)

    def c_top():
        out = {}
        for v in ('Grid', 'List'):
            show(s, v); goto(s, 2)
            for how, act, p in (('next', next_page, 3), ('previous', prev_page, 2), ('number', lambda s: goto(s, 1), 1)):
                to_bottom(s); before = offset(s); act(s); time.sleep(1); after = offset(s)
                need(abs(after) < 1, f'{v} {how}: still scrolled by {after}'); expect(s, p, 3, TOTAL); s.shot(f'04-{v.lower()}-after-{how}')
                out[f'{v} {how}'] = f'{before:.0f} -> {after:.0f}'
        show(s, 'Grid'); return out
    check('04 scrolls to the top after a page change', c_top, s)

    def c_product():
        for v in ('Grid', 'List'):
            show(s, v); goto(s, 2); expect(s, 2, 3, TOTAL, span(25, 48))
            s.click(id='productImage', nth=top_left(s)); s.wait(text='Add to cart'); time.sleep(1.5); need(s.has(nm(25)), s.texts()[:20]); s.shot(f'05-{v.lower()}-product')
            s.click(text='←  Back'); time.sleep(1.5); expect(s, 2, 3, TOTAL, span(25, 48)); s.shot(f'05-{v.lower()}-back')
        show(s, 'Grid'); return True
    check('05 back from a product keeps the page', c_product, s)

    def c_search():
        out = {}
        fresh(s, 'paging', TOTAL); goto(s, 2)
        s.search('wfortynine', 49); by_name(s); out['49'] = expect(s, 1, 3, 49, span(1, 24)); s.shot('06-search-49')
        goto(s, 3); expect(s, 3, 3, 49, [nm(49)]); s.shot('06-search-49-page3-one-item')
        s.search('wspill', 25); out['25'] = expect(s, 1, 2, 25); s.shot('06-search-25')
        next_page(s); expect(s, 2, 2, 25); need(len(names(s)) == 1, names(s)); s.shot('06-search-25-page2')
        s.search('wexact', 24); out['24'] = expect(s, 1, 1, 24); s.shot('06-search-24')
        s.search('wsolo', 1); out['1'] = expect(s, 1, 1, 1, [nm(1)]); s.shot('06-search-1')
        return out
    check('06 a new search starts on page 1', c_search, s)

    def c_empty():
        fresh(s, 'paging', TOTAL); goto(s, 2)
        s.search('wnothing', 0)
        for v in ('Grid', 'List'):
            show(s, v); expect(s, 0, 0, 0, []); need(not [t for t in s.texts() if re.search(r'\bnan\b|undefined', t, re.I)], s.texts())
            for i in ('backButton', 'currentPageTextField', 'forwardButton'):
                r = s.ask('click', id=i); need(r.get('error') == 'disabled', f'{i} can be clicked: {r}')
            s.shot(f'07-no-results-{v.lower()}')
        show(s, 'Grid'); s.search('wspill', 25); expect(s, 1, 2, 25); return title(s)
    check('07 no results', c_empty, s)

    def c_category():
        out = {}
        go_home(s); cats = json.loads(s.ev(f'(function() {{ var l = Backend.getCategoryList(); return JSON.stringify([l[{CAT_A}].name, l[{CAT_B}].name]) }})()', id='categoryThumbnail'))
        s.shot('08-home')
        for c, name, total, first in ((CAT_A, cats[0], 30, 1), (CAT_B, cats[1], 31, 31), (CAT_A, cats[0], 30, 1)):
            go_home(s); s.click(id='categoryThumbnail', nth=c); by_name(s)
            out.setdefault(f'{name} ({total})', expect(s, 1, 2, total, span(first, first + 23))); s.shot(f'08-category-{c}-page1')
            next_page(s); expect(s, 2, 2, total, span(first + 24, first + total - 1)); s.shot(f'08-category-{c}-page2')
        return out
    check('08 another category starts on page 1', c_category, s)

    def c_sort():
        out = {}
        fresh(s, 'paging', TOTAL); by_name(s)
        for sort, first in (('Most Recent', None), ('Price - Low to High', 1), ('Price - High to Low', 61), ('Default', None), ('Name - A to Z', 1)):
            goto(s, 2); expect(s, 2, 3, TOTAL); s.pick('sortBox', sort); out[sort] = expect(s, 1, 3, TOTAL)
            got = names(s); need(len(got) == 24 and (first is None or got[0] == nm(first)), f'{sort}: {got[:3]}'); out[sort] += f', first {got[0]}'
            s.shot('09-sort-' + re.sub(r'\W+', '-', sort).lower())
        return out
    check('09 another sorting starts on page 1', c_sort, s)

    def c_filter():
        def switch(): return nsfw_switch(s)
        fresh(s, 'paging', TOTAL); by_name(s); out = {}
        goto(s, 3); expect(s, 3, 3, TOTAL); need(switch() is True, 'switch not on'); out['hide NSFW on, from page 3'] = expect(s, 1, 3, 56, span(1, 24)); s.shot('10-nsfw-hidden')
        goto(s, 2); expect(s, 2, 3, 56); need(switch() is False, 'switch not off'); out['hide NSFW off, from page 2'] = expect(s, 1, 3, TOTAL, span(1, 24)); s.shot('10-nsfw-shown')
        return out
    check('10 the content filter starts on page 1', c_filter, s)

    def c_late():
        key_of = s.listings()[nm(1)][0]
        (NET / 'hold').write_text(key_of)
        try:
            s.restart_window(); s.search('paging', TOTAL - 1); by_name(s); expect(s, 1, 3, TOTAL - 1, span(2, 25))
            next_page(s); expect(s, 2, 3, TOTAL - 1, span(26, 49)); s.shot('11-page2-before-the-late-item')
        finally: (NET / 'hold').unlink(missing_ok=True)
        expect(s, 2, 3, TOTAL, span(26, 49), sec=60); s.shot('11-page2-after-the-late-item')
        next_page(s); expect(s, 3, 3, TOTAL, span(49, 61)); prev_page(s); expect(s, 2, 3, TOTAL, span(25, 48)); prev_page(s); expect(s, 1, 3, TOTAL, span(1, 24))
        return {'before': heading(2, 3, TOTAL - 1) + ', first ' + nm(26), 'after': heading(2, 3, TOTAL) + ', first ' + nm(26)}
    check('11 a listing that arrives late leaves you on your page', c_late, s)

    def c_keys():
        out = {}
        fresh(s, 'paging', TOTAL); by_name(s)
        def to_field():
            s.click(id='currentPageTextField'); need(focused(s) == 'currentPageTextField', f'focus on {focused(s)!r}')
        goto(s, 2); to_field(); key(s, KEY_BACKTAB); need(focused(s) == 'backButton', f'Shift+Tab: {focused(s)!r}'); s.shot('12-focus-previous')
        key(s, KEY_TAB); need(focused(s) == 'currentPageTextField', f'Tab: {focused(s)!r}'); s.shot('12-focus-number')
        key(s, KEY_TAB); need(focused(s) == 'forwardButton', f'Tab: {focused(s)!r}'); s.shot('12-focus-next')
        key(s, KEY_RETURN); expect(s, 3, 3, TOTAL); out['Return on Next'] = title(s)
        to_field(); key(s, KEY_BACKTAB); key(s, KEY_RETURN); expect(s, 2, 3, TOTAL); out['Return on Previous'] = title(s)
        to_field(); key(s, KEY_TAB); key(s, KEY_ENTER); expect(s, 3, 3, TOTAL); out['keypad Enter on Next'] = title(s)
        to_field(); key(s, KEY_BACKTAB); key(s, KEY_SPACE); expect(s, 2, 3, TOTAL); out['Space on Previous'] = title(s)
        goto(s, 1); to_field(); key(s, KEY_BACKTAB); out['Shift+Tab from the number on page 1'] = focused(s); need(focused(s) != 'backButton', 'disabled Previous takes focus')
        for v in ('Grid', 'List'):
            show(s, v); goto(s, 2); s.click(id='searchField'); s.wait(id='sortBox'); seen = []
            for i in range(150):
                key(s, KEY_TAB); on = focused(s)
                if on and on not in seen: seen.append(on)
                if 'forwardButton' in seen: break
            out[f'{v}: Tab from the search box reaches'] = f'{seen} after {i + 1} presses'
            need([x for x in seen if x in ('backButton', 'currentPageTextField', 'forwardButton')] == ['backButton', 'currentPageTextField', 'forwardButton'], seen)
            s.shot(f'12-tab-walk-{v.lower()}'); key(s, KEY_RETURN); expect(s, 3, 3, TOTAL)
        show(s, 'Grid'); return out
    check('12 Tab and Enter', c_keys, s)

    def c_small():
        fresh(s, 'paging', TOTAL); by_name(s); s.ask('resize', w=1024, h=600); time.sleep(2)
        try:
            for v in ('Grid', 'List'):
                show(s, v); goto(s, 2); expect(s, 2, 3, TOTAL); s.shot(f'13-smallest-window-{v.lower()}')
                button = s.find(id='forwardButton')[0]; need(button['y'] + button['h'] / 2 <= button['window_h'] and button['whole'], f'the bar is cut off: {button}')
                to_bottom(s); s.shot(f'13-smallest-window-{v.lower()}-bottom')
        finally: s.ask('resize', w=1200, h=1000); time.sleep(1)
        show(s, 'Grid'); return True
    check('13 smallest window', c_small, s)
    check('14 warnings', lambda: warnings_of(s), s)
    def c_clean():
        note('end'); need(not R.get('warnings after'), R.get('warnings after')); return 'no TypeError in the window log'
    check('15 window log', c_clean, s)

def warnings_of(s):
    """which step makes the listing delegates log a TypeError; the same steps on main and on this branch"""
    s.restart_window(); out, seen = [], [0]
    def step(label, f):
        f(); time.sleep(3)
        lines = (OUT / 'shop-gui.log').read_text(errors='replace').splitlines()
        new = [l for l in lines[seen[0]:] if 'TypeError' in l]; seen[0] = len(lines)
        out.append(f'{label}: {len(new)}' + (' ' + str(sorted({l.split('qml/')[-1].split(' TypeError')[0] for l in new})) if new else '')); say('WARNINGS', out[-1])
    step('login', lambda: None)
    step('search paging', lambda: s.search('paging', TOTAL)); step('sort by name', lambda: by_name(s))
    step('NSFW on, grid', lambda: nsfw_switch(s)); step('NSFW off, grid', lambda: nsfw_switch(s))
    step('list view', lambda: show(s, 'List')); step('NSFW on, list', lambda: nsfw_switch(s)); step('NSFW off, list', lambda: nsfw_switch(s))
    step('grid view', lambda: show(s, 'Grid'))
    step('search wspill', lambda: s.search('wspill', 25)); step('search paging again', lambda: s.search('paging', TOTAL))
    step('sort price high', lambda: s.pick('sortBox', 'Price - High to Low'))
    step('NSFW on, older pages behind', lambda: nsfw_switch(s)); step('NSFW off, older pages behind', lambda: nsfw_switch(s))
    step('sort by name, older pages behind', lambda: by_name(s))
    s.shot('14-warnings-end'); return out

def main_title():
    """main 8e5dbf14, same data: only the heading"""
    s = setup()
    def c_main():
        s.search('paging', TOTAL, sec=400)
        got = [t for t in s.texts() if '(Results:' in t][0]; s.shot('00-main-heading')
        need(re.search(r'Page nan of undefined', got, re.I), f'main shows {got!r}'); return got
    check('00 heading on main', c_main, s)
    check('00 warnings on main', lambda: warnings_of(s), s)

try:
    {'paging': paging, 'main': main_title}[MODE]()
except BaseException as e:
    R['failed'].append(['setup', str(e)[:900]]); say('FAILED setup', e); traceback.print_exc()
    for p in people_seen:
        try:
            if p.app: p.shot('FAILED-setup'); say('screen:', p.texts()[:40])
        except Exception as x: say('no picture', x)
finally:
    for line in (OUT / 'shop-gui.log').read_text(errors='replace').splitlines() if (OUT / 'shop-gui.log').exists() else []:
        if re.search(r'TypeError|ReferenceError|Binding loop|Unable to assign', line): R.setdefault('qml messages', []).append(line[-300:])
    for p in reversed(running):
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    save()
    for line in sorted(set(R.get('qml messages', []))): say('QML', line)
    for x in R['passed']: say('RESULT PASS', x)
    for x in R['failed']: say('RESULT FAIL', x[0], x[1][:300])
sys.exit(bool(R['failed']) or not R['passed'])
