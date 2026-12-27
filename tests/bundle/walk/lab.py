#!/usr/bin/env python3
"""Thirteen changes stacked, clicked through real neroshop windows: lab.py MODE APP_DIR OUT_DIR (root, Linux, throw-away machine).

MODE  forms    12 price, 17 precision, 19 lost reply, 14 missing quote, 20 price sort, 21 reviews
      chat     16 message draft and delivery, 11 profile filters (from a product and from a message, after restarts)
      orders   13 order notes, 15 split checkout, 18 listing that does not load, 04 orders sent again, 02 reopen
The number in front of every check is the row of the change in the send order.

Every person has a network namespace, a home directory, a screen, an own neroshopd and neroshop. A further neroshopd is
the only bootstrap node: its onion address replaces the public one in the programs, so nobody reaches the public network.
The programs are otherwise unchanged; driver.cpp (LD_PRELOAD) clicks them. SIMULATED: Tor (./faketor, no delays), the
price service (./rates.py, fixed prices). No wallet connects to a Monero node."""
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
            start(s.ns(sys.executable, HERE.parent / 'paging/hold.py', NET / 'hold'), 'hold.log')
            sp.run(s.ns('iptables', '-t', 'nat', '-A', 'OUTPUT', '-p', 'tcp', '-d', '127.0.0.1', '--dport', '50880', '-m', 'mark', '!', '--mark', '1', '-j', 'REDIRECT', '--to-ports', '50999'), check=True)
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
        return [f['text'] for f in sorted(found, key=lambda f: (round(f['y'] / 150), f['x']))]

ONLY = {'cartbase': {'32 added to cart'}}
def check(name, f, people=()):
    """one change; a failure is recorded with a picture, the windows are restarted and the next one still runs"""
    if MODE in ONLY and name not in ONLY[MODE]: return
    say('=== ', name)
    try: R[name] = f(); R['passed'].append(name); say('PASSED', name, R[name])
    except Exception as e:
        R['failed'].append([name, str(e)[:900]]); say('FAILED', name, e); traceback.print_exc()
        for p in people:
            try:
                if p.app: p.shot('FAILED-' + name.split()[0]); say(p.name, 'screen:', [x[:120] for x in p.texts() if not re.match(r'\d+\.   ', x)][:60])
            except Exception as x: say(p.name, 'no picture', x)
        for p in people:
            try:
                if p.daemon: p.signal_daemon(signal.SIGCONT)
                if p.words and p.daemon and p.daemon.poll() is None: p.restart_window()
            except Exception as x: say(p.name, 'no restart', x)
    save()
def save(): (OUT / 'result.json').write_text(json.dumps(R, indent=1, default=str))

def prepare():
    (NET / 'hosts').write_text('127.0.0.1 localhost\n127.0.0.1 api.coinmarketcap.com\n')
    sp.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=api.coinmarketcap.com',
            '-addext', 'subjectAltName=DNS:api.coinmarketcap.com', '-keyout', str(NET / 'key.pem'), '-out', str(NET / 'cert.pem')], check=True, capture_output=True)
    pathlib.Path('/usr/local/share/ca-certificates/stack13.crt').write_bytes((NET / 'cert.pem').read_bytes())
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

# ---------------------------------------------------------------- forms
def forms():
    seed, seller, buyer = setup('seller', 'buyer')
    both = (seller, buyer)
    rates(True)
    names = ['Sortme zero', 'Sortme five', 'Sortme xmr', 'Sortme thirty']
    def sort_listings():
        if 'Sortme zero' not in seller.listings(): seller.sell('Sortme zero', '0', currency='USD')
        seller.sell('Sortme five', '5', currency='USD'); seller.sell('Sortme xmr', '0.1'); seller.sell('Sortme thirty', '30', currency='USD')
        return True
    check('setup sort listings', sort_listings, both)
    def c21():
        rates(True); key, v = seller.listings()['Sortme five']
        seller.restart_window(); seller.ev(f'User.rateItem("{v["id"]}", 4, "fine")'); time.sleep(8)
        rating = until(lambda: list(seller.records('product_rating')), 60, 'no rating stored')[0]
        (NET / 'hold').write_text(rating)
        try:
            buyer.restart_window(); buyer.open_product('five'); time.sleep(3)
            need(buyer.has('No reviews yet') and not buyer.has('(1 reviews)'), f'the review was not held: {buyer.texts()[:30]}'); buyer.shot('21-before-the-review')
        finally: (NET / 'hold').unlink(missing_ok=True)
        until(lambda: buyer.has('(1 reviews)'), 30, 'the open page does not get the review'); buyer.shot('21-review-arrived')
        buyer.restart_window(); buyer.search('Sortme', 4) # a new window: no rating in memory, the grid and then the page ask for it
        buyer.shot('21-grid'); buyer.open_product('five')
        until(lambda: buyer.has('(1 reviews)'), 60, f'no review on the product page: {buyer.texts()[:30]}'); buyer.shot('21-product-review')
        buyer.click(id='backButton'); time.sleep(3); buyer.shot('21-after-back'); buyer.open_product('five')
        until(lambda: buyer.has('(1 reviews)'), 60, 'no review on the second visit')
        log = (OUT / 'buyer-gui.log').read_text(errors='replace'); bad = [l for l in log.splitlines() if 'ProductRatings' in l or ('ProductPage.qml' in l and 'Error' in l)]
        need(not bad, f'QML errors: {bad[:4]}'); return {'product page': '(1 reviews)', 'twice': True}
    check('21 reviews', c21, both)

# ---------------------------------------------------------------- chat
def chat():
    seed, seller, buyer = setup('seller', 'buyer')
    both = (seller, buyer)
    seller.sell('Plain item', '0.5'); seller.sell('Spicy item', '0.5', nsfw=True); seller.sell('Shady item', '0.5', category='Illicit Goods & Services')
    def to_seller():
        buyer.open_product('Plain'); buyer.click(id='sellerNameText'); buyer.wait(text='Message', type='Button'); time.sleep(1)
    def open_thread(p):
        """Messages, the first sender"""
        p.click(id='messagesButton'); time.sleep(2); p.click(id='senderNameIdText', nth=0); time.sleep(2)
    def send(p, text):
        p.click(text='Message', type='Button'); p.wait(id='messageTextArea'); need(p.ask('paste', value=text, id='messageTextArea').get('ok'), 'paste'); time.sleep(0.6)
    def ask():
        to_seller(); send(buyer, 'Is it still there?'); buyer.click(text='Send', type='Button'); time.sleep(8)
        def arrived():
            seller.restart_window(); open_thread(seller); return any(f['text'] == 'Is it still there?' for f in seller.find(id='contentText'))
        until(arrived, 120, 'the message does not arrive', 10); return True
    check('16 a message arrives', ask, both)
    def reply():
        seller.click(id='senderIdText', nth=0); seller.wait(text='Message', type='Button'); send(seller, 'Yes, still there.'); seller.click(text='Send', type='Button'); time.sleep(8); return True
    check('setup reply from the seller', reply, both)
    def listed():
        time.sleep(1.5); value = buyer.ev('(function() { var o = []; for (var i = 0; i < seller.rowCount(); i++) o.push(seller.data(seller.index(i, 0), 257).product_name); return o.sort().join("|") })()', id='profilePage')
        return value.split('|') if value else []
    def c11():
        out = {}
        buyer.click(id='settingsButton'); time.sleep(1)
        for tab in [f['text'] for f in buyer.find(type='TabButton')]:
            buyer.ask('click', type='TabButton', text=tab); time.sleep(0.6)
            if buyer.find(id='hideNsfwProductsSwitch'): break
        was = buyer.reveal(id='hideNsfwProductsSwitch')['checked']
        if was: buyer.click(id='hideNsfwProductsSwitch') # switch it off by hand, to see that a restart keeps it
        need(not buyer.find(id='hideNsfwProductsSwitch')[0]['checked'], 'switch still on'); buyer.shot('11-switch-off'); buyer.restart_window()
        out['switch after restart'] = buyer.ev('settingsDialog.hideNsfwProducts', id='searchField'); need(out['switch after restart'] is False, 'the switch was not kept')
        for nsfw, illicit in ((False, False), (True, False), (False, True), (True, True)):
            buyer.close_window(); buyer.conf(hide_nsfw_products=nsfw, hide_illegal_products=illicit); buyer.open(); buyer.login()
            want = sorted(['Plain item'] + ([] if nsfw else ['Spicy item']) + ([] if illicit else ['Shady item']))
            label = f'hide nsfw={int(nsfw)} illicit={int(illicit)}'
            def look(entry):
                got = listed()
                for _ in range(20): # the listings come one by one
                    if got == want: break
                    got = listed()
                time.sleep(3); got = listed(); buyer.shot(f'11-{entry}-nsfw{int(nsfw)}-illicit{int(illicit)}')
                need(got == want, f'{entry}, {label}: {got}, expected {want}'); return got
            to_seller(); out[label + ', from the product'] = look('product')
            open_thread(buyer); buyer.click(id='senderIdText', nth=0); buyer.wait(text='Message', type='Button'); out[label + ', from a message'] = look('message')
        return out
    check('11 profile filters', c11, both)

# ---------------------------------------------------------------- orders
def orders():
    seed, seller, buyer, other = setup('seller', 'buyer', 'other')
    all_ = (seller, buyer, other)
    rates(True)
    seller.sell('Alpha item', '0.5'); other.sell('Bravo item', '0.2')
    def cart_text(): return buyer.find(id='cartButtonText')[0]['text']
    def add(word):
        buyer.open_product(word); before = int(cart_text()); buyer.click(text='Add to cart', type='Button')
        until(lambda: int(cart_text()) == before + 1, 30, f'{word} not added: {buyer.texts()[-8:]}')
    def open_cart(): buyer.click(id='cartButton'); buyer.wait(text='Checkout', type='Button'); time.sleep(1.5)
    def place():
        buyer.click(text='Checkout', type='Button'); buyer.wait(text='Place order', type='Button'); time.sleep(1); buyer.shot('13-checkout'); buyer.click(text='Place order', type='Button'); time.sleep(6)
    def buy():
        add('Alpha'); add('Bravo'); need(len(buyer.cart_rows()) == 2, 'setup'); buyer.shot('18-in-cart'); n = len(buyer.records('order')); open_cart(); place()
        until(lambda: len(buyer.records('order')) >= n + 2, 60, f'no two orders: {buyer.texts()[-12:]}'); buyer.shot('18-ordered')
        need(not buyer.cart_rows(), f'left in the cart: {buyer.cart_rows()}'); return {'orders': len(buyer.records('order')) - n}
    check('18 order from two sellers', buy, all_)
# ---------------------------------------------------------------- trade: small steps on the home page, catalog, product, seller and store pages
def trade():
    seed, seller, buyer = setup('seller', 'buyer')
    both = (seller, buyer); rates(True)
    names = ['Sortme cherry', 'Sortme apple', 'Sortme banana']
    for name, price, currency in zip(names, ('60', '0.1', '0.2'), ('USD', 'XMR', 'XMR')): seller.sell(name, price, currency=currency) # 1 XMR is $200 here
    seller.sell('Lonely thing', '0.5')
    def sort_kept():
        buyer.search('Sortme', 3); first = buyer.order_of(names); buyer.pick('sortBox', 'Price - Low to High'); time.sleep(1); want = ['Sortme apple', 'Sortme banana', 'Sortme cherry']
        need(buyer.order_of(names) == want, f'price order {buyer.order_of(names)}'); buyer.search('Lonely', 1); buyer.search('Sortme', 3); buyer.shot('30-sort-kept')
        label = buyer.find(id='sortBox')[0].get('displayText'); got = buyer.order_of(names); need(label == 'Price - Low to High' and got == want, f'{label}: {got}')
        buyer.pick('sortBox', 'Name - A to Z'); buyer.search('Lonely', 1); buyer.search('Sortme', 3); need(buyer.find(id='sortBox')[0].get('displayText') == 'Name - A to Z' and buyer.order_of(names) == want, 'name order not kept')
        buyer.restart_window(); buyer.search('Sortme', 3); label = buyer.find(id='sortBox')[0].get('displayText'); need(label == 'Default', f'a new session starts with {label}')
        return {'first': first, 'kept': got}
    check('30 sort kept', sort_kept, both)
    def no_rate():
        # cherry costs 60 USD, which is 0.3 XMR, but only with a rate. Without one it comes last in both directions
        out = {}
        try:
            buyer.close_window(); rates(False); buyer.open(); buyer.login(); buyer.search('Sortme', 3)
            for label, want in (('Price - Low to High', ['Sortme apple', 'Sortme banana', 'Sortme cherry']), ('Price - High to Low', ['Sortme banana', 'Sortme apple', 'Sortme cherry'])):
                buyer.pick('sortBox', label); time.sleep(1.5); out[label] = buyer.order_of(names); buyer.shot('36-no-rate-' + label.split()[2].lower()); need(out[label] == want, f'{label}: {out[label]}')
                buyer.ev('catalogPage.model.queryChanged()', id='sortBox'); time.sleep(2); need(buyer.order_of(names) == want, f'{label} after a refresh: {buyer.order_of(names)}')
        finally: rates(True); buyer.restart_window()
        buyer.search('Sortme', 3); buyer.pick('sortBox', 'Price - High to Low'); time.sleep(1.5); got = buyer.order_of(names); need(got == ['Sortme cherry', 'Sortme banana', 'Sortme apple'], f'with a rate again: {got}')
        buyer.restart_window(); return out
    check('36 price order without a rate', no_rate, both)
    def empty_category():
        buyer.click(id='neroshopLogoImageButton'); time.sleep(2)
        tiles = [f for f in buyer.find(id='categoryTile') if f['shown']]; need(tiles, 'no tiles')
        n = buyer.ev('(function() { for (var i = 0; i < categoryRepeater.count; i++) if (categoryRepeater.itemAt(i).listingCount === 0) return i; return -1 })()', id='categoryTile'); need(n >= 0, 'no empty category')
        r = buyer.ask('click', id='categoryTile', nth=int(n)); need(r.get('ok'), str(r)); time.sleep(0.7); has = buyer.has('No listings in this category'); buyer.shot('31-empty-category')
        need(has, f'no notice: {buyer.texts()[-15:]}'); need(buyer.find(id='categoryTile'), 'left the home page')
        full = buyer.ev('(function() { for (var i = 0; i < categoryRepeater.count; i++) if (categoryRepeater.itemAt(i).listingCount > 0) return i; return -1 })()', id='categoryTile')
        if full >= 0:
            need(buyer.ask('click', id='categoryTile', nth=int(full)).get('ok'), 'click full'); buyer.wait(id='sortBox'); time.sleep(1); buyer.shot('31-full-category')
        return {'empty': n, 'opened': full}
    check('31 empty category', empty_category, both)
    def added():
        buyer.open_product('Lonely'); buyer.wait(text='Add to cart', type='Button')
        for n in (1, 2):
            buyer.click(text='Add to cart', type='Button'); until(lambda: list(dict(buyer.cart_rows()).values()) == [n], 30, f'{n}: {buyer.cart_rows()} {buyer.texts()[-8:]}')
        buyer.shot('32-added'); return dict(buyer.cart_rows())
    check('32 add to cart', added, both)
try:
    {'forms': forms, 'chat': chat, 'orders': orders, 'ordersbase': orders, 'trade': trade}[MODE]()
except BaseException as e:
    R['failed'].append(['setup', str(e)[:900]]); say('FAILED setup', e); traceback.print_exc()
finally:
    for p in reversed(running):
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    save()
    for x in R['passed']: say('RESULT PASS', x)
    for x in R['failed']: say('RESULT FAIL', x[0], x[1][:300])
sys.exit(bool(R['failed']) or not R['passed'])
