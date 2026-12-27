#!/usr/bin/env python3
"""Product page and price sort in real windows. lab.py MODE APP_DIR OUT_DIR. SIMULATED Tor and price service."""
import base64, datetime, json, os, pathlib, pty, re, secrets, signal, socket, sqlite3, subprocess as sp, sys, threading, time, traceback

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, APP, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, NET = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), pathlib.Path('/srv/net')
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
R = {'mode': MODE, 'steps': [], 'passed': [], 'failed': []}
running, shots, seed_onion = [], [0], ['']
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
        shots[0] += 1; name = f'{MODE}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.8)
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
        if s.name == 'buyer': s.ask('resize', w=1200, h=1000)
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

def save(): (OUT / 'result.json').write_text(json.dumps(R, indent=1, default=str))

def prepare():
    (NET / 'hosts').write_text('127.0.0.1 localhost\n127.0.0.1 api.coinmarketcap.com\n')
    sp.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=api.coinmarketcap.com',
            '-addext', 'subjectAltName=DNS:api.coinmarketcap.com', '-keyout', str(NET / 'key.pem'), '-out', str(NET / 'cert.pem')], check=True, capture_output=True)
    pathlib.Path('/usr/local/share/ca-certificates/pp.crt').write_bytes((NET / 'cert.pem').read_bytes())
    sp.run(['update-ca-certificates'], check=True, capture_output=True)
    start([sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on', LOOP / 'api.coinmarketca-443'], 'rates.log')

def setup(*names):
    prepare()
    seed = Person('seed'); hs = seed.cfg / 'tor/hidden_service'; hs.parent.mkdir(parents=True, exist_ok=True); hs.mkdir(mode=0o700)
    (hs / 'hostname').write_text(base64.b32encode(os.urandom(35)).decode().lower() + '.onion\n')
    seed_onion[0] = (hs / 'hostname').read_text().strip(); need(len(seed_onion[0]) == len(PUBLIC_ONION), 'onion length')
    seed.start_daemon(); say('seed node runs')
    people = [Person(n, f':{11 + i}') for i, n in enumerate(names)]
    for p in people:
        sp.run(['convert', '-size', '200x150', 'xc:steelblue', '-fill', 'white', '-draw', 'circle 100,75 100,40', str(p.home / 'root/pics/p.png')], check=True)
        p.start_daemon(); p.holder(); p.open(); p.register()
    return [seed] + people

def result(name, got, want):
    ok = got == want
    R['passed' if ok else 'failed'].append(name if ok else [name, got, want])
    say('RESULT', MODE, 'PASS' if ok else 'FAIL', name, 'got', got, '' if ok else 'want %s' % (want,)); save()

def run():
    seed, seller, buyer = setup('seller', 'buyer')
    rates(True)
    z, five, x, thirty = names = ['Item zero', 'Item five', 'Item xmr', 'Item thirty']
    seller.sell(z, '0', currency='USD'); seller.sell(five, '5', currency='USD'); seller.sell(x, '0.1'); seller.sell(thirty, '30', currency='USD')
    def one(id):
        f = [f for f in buyer.find(id=id)]
        return f[0]['text'] if f else None
    def page():
        return [one('priceMonero'), one('priceFiat'), bool(buyer.find(id='moneroSymbol'))]
    def header(): return one('priceDisplayText') is not None
    NONE = {'zero': ['0.000000000000', '$0.00 USD', True], 'five': [None, '$5.00 USD', False], 'xmr': ['0.100000000000', None, True]}
    QUOTE = {'zero': ['0.000000000000', '$0.00 USD', True], 'five': ['0.025000000000', '$5.00 USD', True], 'xmr': ['0.100000000000', '$20.00 USD', True]}
    MODES = ('all', 'fiat only', 'monero only')
    def look(item, quoted, want):
        for i, mode in enumerate(MODES):
            buyer.ev(f'settingsDialog.catalogPriceBox.currentIndex = {i}', id='backButton'); time.sleep(1.5)
            what = f'{item}, {quoted}, {mode}'
            result('page: ' + what, page(), want[item]); buyer.shot('page-' + what.replace(', ', '-').replace(' ', '_'))
        buyer.ev('settingsDialog.catalogPriceBox.currentIndex = 0', id='backButton')
    for item in ('five', 'xmr', 'zero'):
        rates(False); buyer.restart_window(); buyer.open_product(item); time.sleep(6)
        result(f'header rate shown: {item}, no quote', header(), False)
        look(item, 'no quote', NONE)
        rates(True)
        try: until(lambda: page() == QUOTE[item] and header(), 45, 'quote back')
        except RuntimeError as e: say(e)
        result(f'header rate shown: {item}, quote back', header(), True)
        look(item, 'quote back', QUOTE)
    def wait_order(want, what):
        try: until(lambda: buyer.order_of(names) == want, 60, what, 1)
        except RuntimeError: pass
        say('price display index', buyer.ev('settingsDialog.catalogPriceBox.currentIndex', id='catalogPage'), 'catalog fiat labels', [f['text'] for f in buyer.find(id='priceFiat')])
        result('sort: ' + what, buyer.order_of(names), want); buyer.shot('sort-' + what.replace(', ', '-').replace(' ', '_'))
    rates(False); buyer.restart_window(); buyer.search('Item', 4)
    buyer.pick('sortBox', 'Price - Low to High'); wait_order([z, x, five, thirty], 'low to high, no quote')
    rates(True); wait_order([z, five, x, thirty], 'low to high, quote arrived')
    rates(False); buyer.restart_window(); buyer.search('Item', 4)
    buyer.pick('sortBox', 'Price - High to Low'); wait_order([x, z, thirty, five], 'high to low, no quote')
    rates(True); wait_order([thirty, x, five, z], 'high to low, quote arrived')

def outage():
    seed, seller, buyer = setup('seller', 'buyer')
    rates(True); seller.sell('Item five', '5', currency='USD')
    def page():
        t = lambda i: next((f['text'] for f in buyer.find(id=i)), None)
        return [t('priceMonero'), t('priceFiat'), bool(buyer.find(id='moneroSymbol'))]
    def header(): return bool(buyer.find(id='priceDisplayText'))
    GOOD, BARE = ['0.025000000000', '$5.00 USD', True], [None, '$5.00 USD', False]
    def state(name, want):
        result(name, [page(), header()], [want, want == GOOD]); buyer.shot(name.replace(', ', '-').replace(' ', '_'))
    buyer.restart_window(); buyer.open_product('five'); until(lambda: page() == GOOD, 60, 'first quote'); time.sleep(5)
    state('source up', GOOD)
    rates(False); down = time.time(); say('price source down')
    for at in (30, 120, 270):
        time.sleep(max(0, down + at - time.time())); state(f'source down for {at} s', GOOD)
    try: until(lambda: page() == BARE and not header(), 120, 'expiry', 2)
    except RuntimeError as e: say(e)
    gone = round(time.time() - down); say('RESULT', MODE, 'price hidden after', gone, 's without the source')
    result('expired between 285 and 320 s', 285 <= gone <= 320, True); state('expired', BARE)
    rates(True)
    try: until(lambda: page() == GOOD and header(), 60, 'recovery')
    except RuntimeError as e: say(e)
    state('source back', GOOD)
    for n, source in enumerate(('Haveno', 'Automatic')):
        rates(False); time.sleep(8); state(f'source down before switch to {source}', GOOD)
        buyer.ev(f'Settings.setString("price_source", "{source}")', id='backButton'); time.sleep(1)
        state(f'switched to {source}, cleared', BARE); time.sleep(10); state(f'switched to {source}, 10 s later', BARE)
        rates(True)
        try: until(lambda: page() == GOOD and header(), 60, 'recovery')
        except RuntimeError as e: say(e)
        state(f'{source}, source back', GOOD)

try: outage() if MODE == 'outage' else run()
except Exception as e:
    traceback.print_exc(); R['failed'].append(['crash', str(e)[:900]]); say('RESULT', MODE, 'CRASH', str(e)[:300])
    for d in (11, 12):
        sp.run(['import', '-display', f':{d}', '-window', 'root', str(OUT / 'shots' / f'crash-{d}.png')], timeout=60)
    save()
finally:
    for p in running:
        try: os.killpg(p.pid, signal.SIGKILL)
        except OSError: pass
say('RESULT', MODE, 'passed', len(R['passed']), 'failed', len(R['failed']))
sys.exit(1 if any(f[0] == 'crash' for f in R['failed']) else 0)
