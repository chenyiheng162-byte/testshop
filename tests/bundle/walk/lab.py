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
    def c17():
        seller.new_item(); seller.fill('Tiny thing', '0.004'); seller.click(id='productNameField'); before = seller.field('productPriceField')
        seller.pick('currencyBox', 'USD'); after = seller.field('productPriceField'); need(float(after) == 0.004, f'USD made it {after!r}')
        seller.publish(); seller.dismiss('too many decimal places'); seller.shot('17-usd-refused'); seller.ok_box()
        need('Tiny thing' not in seller.listings(), 'listed with too many decimals')
        seller.pick('currencyBox', 'XMR'); back = seller.field('productPriceField'); need(float(back) == 0.004, f'back in XMR: {back!r}')
        seller.shot('17-back-in-xmr'); seller.publish(); seller.closed(); need(seller.listings()['Tiny thing'][1]['price'] == 0.004, 'price changed')
        return {'xmr': before, 'usd': after, 'xmr again': back}
    check('17 precision', c17, both)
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
    long, fits = '长' * 157, '长' * 156 + 'ok'
    def c16():
        to_seller(); send(buyer, long)
        need(buyer.field('messageTextArea') == long, 'paste failed')
        need(buyer.has('471 / 470 bytes'), f'no byte count: {buyer.texts()[-10:]}'); button = buyer.find(text='Send', type='Button')[0]
        need(not button['enabled'], 'Send is enabled at 471 bytes'); buyer.ask('click', text='Send', type='Button'); time.sleep(1)
        need(buyer.field('messageTextArea') == long, 'the draft is gone'); buyer.shot('16-471-bytes')
        need(buyer.ask('paste', value=fits, id='messageTextArea').get('ok'), 'paste'); time.sleep(0.6)
        need(buyer.has('470 / 470 bytes') and buyer.find(text='Send', type='Button')[0]['enabled'], 'Send is off at 470 bytes'); buyer.shot('16-470-bytes')
        buyer.click(text='Send', type='Button'); time.sleep(8)
        def arrived():
            seller.restart_window(); open_thread(seller); return any(f['text'] == fits for f in seller.find(id='contentText'))
        until(arrived, 120, f'the message does not arrive', 10); seller.shot('16-seller-received')
        return {'471 bytes': 'Send off, draft kept', '470 bytes': 'delivered and readable by the seller'}
    check('16 message draft', c16, both)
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
    ordered = {}
    def c02():
        time.sleep(10)
        # peers that do not answer make every put of the republishing take seconds
        for p in (seed, seller, other): p.signal_daemon(signal.SIGSTOP)
        try:
            mark = buyer.log.stat().st_size; daemon = buyer.daemon; buyer.release(); buyer.close_window(); time.sleep(6)
            need(daemon.poll() is None, 'neroshopd ended before the window could be reopened: not slow enough to test')
            buyer.open(); time.sleep(25)
        finally:
            for p in (seed, seller, other): p.signal_daemon(signal.SIGCONT)
        buyer.login(); time.sleep(45); tail = buyer.log.read_bytes()[mark:].decode(errors='replace')
        need(daemon.poll() is None, f'neroshopd exited under the reopened window: {tail[-600:]}')
        buyer.holder(); buyer.search('Alpha', 1); buyer.shot('02-reopened')
        need('Republishing was interrupted' in tail, f'republishing was not interrupted: {tail[-900:]}')
        return {'daemon kept running': True, 'log': 'Republishing was interrupted'}
    check('02 reopen', c02, all_)
    def c18():
        add('Alpha'); add('Bravo'); need(len(buyer.cart_rows()) == 2, 'setup'); buyer.close_window()
        # Bravo cannot be found any more: its seller leaves, and the two nodes that hold the listing in memory restart
        other.stop_daemon(); seller.stop_daemon(); buyer.stop_daemon(); stop(seed.daemon); time.sleep(63)
        for f in seed.home.glob('**/data.sqlite3'): f.unlink()
        seed.start_daemon(); seller.start_daemon(); seller.holder(); buyer.start_daemon(); buyer.holder(); buyer.open(); buyer.login()
        open_cart(); buyer.shot('18-listing-missing')
        out = {'cart rows after login': len(buyer.cart_rows()), 'unnamed row on the page': buyer.has('Listing name unavailable')}
        need(len(buyer.cart_rows()) == 2 and len(buyer.find(text='Remove', type='Button')) == 2, f'a row was lost: {out} {buyer.texts()[-12:]}')
        need(out['unnamed row on the page'], f'the listing still loads, nothing was tested: {buyer.texts()[-12:]}')
        n = len(buyer.records('order')); place(); need(len(buyer.cart_rows()) == 2 and len(buyer.records('order')) == n, 'checkout with a missing listing changed something')
        buyer.click(id='cartButton'); time.sleep(2)
        rows = sorted((t for t in buyer.find(texts=True) if t['text'] in ('Alpha item', 'Listing name unavailable')), key=lambda t: t['y'])
        buttons = buyer.find(text='Remove', type='Button'); y = next(t['y'] for t in rows if t['text'] == 'Listing name unavailable')
        gone = min(range(len(buttons)), key=lambda i: abs(buttons[i]['y'] - y))
        need(buyer.ask('click', text='Remove', type='Button', nth=gone).get('ok'), 'Remove'); time.sleep(1.5); buyer.shot('18-removed')
        need(len(buyer.cart_rows()) == 1, f'Remove did not work: {buyer.cart_rows()}')
        buyer.restart_window(); need(len(buyer.cart_rows()) == 1, 'the removed row is back'); return out
    check('18 listing does not load', c18, all_)
    def minus():
        have = dict(buyer.cart_rows()); buyer.open_product('Alpha'); before = int(cart_text()); buyer.click(text='Add to cart', type='Button')
        until(lambda: int(cart_text()) == before + 1, 30, 'not added'); key = buyer.listings().get('Alpha item', [None])[0]; rows = dict(buyer.cart_rows()); open_cart(); buyer.shot('18-before-minus')
        buyer.click(text='−1', type='Button', nth=0); time.sleep(1); after = dict(buyer.cart_rows()); buyer.shot('18-after-minus')
        need(sum(after.values()) == sum(rows.values()) - 1 and len(after) == len(rows), f'{have} {rows} {after}'); return {'before': sum(rows.values()), 'after': sum(after.values())}
    check('18 minus one', minus, all_)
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
        # Right after signing in, and again later: every answer is written down. An earlier run was told "out of stock" with five in stock
        said = {}
        for wait_s in (0, 15, 40):
            buyer.restart_window(); time.sleep(wait_s); buyer.open_product('apple'); buyer.wait(text='Add to cart', type='Button'); t = time.time(); r = buyer.ask('click', text='Add to cart', type='Button'); took = time.time() - t; time.sleep(0.5)
            said[f'{wait_s} s after signing in'] = [round(took, 2), 'out of stock' if buyer.has('out of stock') else sum(dict(buyer.cart_rows()).values())]; buyer.shot(f'32-after-{wait_s}')
        say('ADD', said)
        if MODE == 'cartbase': return said
        for k, v in list(dict(buyer.cart_rows()).items()): buyer.ev(f'User.removeFromCart("{k}", {v})', id='searchField')
        buyer.open_product('Lonely'); out = {'before': said}
        for ask, message in ((4, 'Added to cart: 4'), (3, 'Added to cart: 1')): # five in stock
            buyer.ev(f'quantityBox.value = {ask}', id='quantityBox'); buyer.click(text='Add to cart', type='Button'); time.sleep(0.3)
            out[str(ask)] = [t for t in buyer.texts() if 'cart' in t.lower()]; buyer.shot(f'32-asked-for-{ask}'); need(message in out[str(ask)], f'{ask}: {out}'); time.sleep(5)
        need(5 in dict(buyer.cart_rows()).values(), str(buyer.cart_rows())); return out
    check('32 added to cart', added, both)
    def rate():
        buyer.open_product('Lonely'); buyer.click(id='sellerNameText'); buyer.wait(text='Message', type='Button'); time.sleep(1.5)
        buyer.ev('rateDialog.open()', id='profilePage'); time.sleep(1); rate_button = lambda: buyer.find(text='Rate', type='Button')[-1]
        def press():
            n = len(buyer.find(text='Rate', type='Button')) - 1; buyer.ask('click', text='Rate', type='Button', nth=n); time.sleep(0.7)
            return buyer.ev('rateDialog.visible', id='profilePage')
        need(not rate_button()['enabled'] and press(), 'nothing chosen: closed'); buyer.shot('33-nothing-chosen')
        buyer.click(text='Positive'); need(not rate_button()['enabled'] and press(), 'no comment: closed'); buyer.shot('33-no-comment')
        buyer.type('quick reply', id='commentTextArea'); need(rate_button()['enabled'], 'still disabled'); buyer.shot('33-ready'); need(not press(), 'did not close'); time.sleep(8)
        got = [v for v in buyer.records('seller_rating').values()]; need(any(v['score'] == 1 and v['comments'] == 'quick reply' for v in got), f'not stored: {got}')
        buyer.shot('33-rated'); return {'stored': [(v['score'], v['comments']) for v in got]}
    check('33 rate the seller', rate, both)
    def inventory():
        seller.click(id='shopButton'); seller.click(text='Inventory', type='Button'); seller.wait(id='editIcon'); time.sleep(1)
    def row(name):
        y = next(f['y'] for f in seller.find(text=name) if f['shown'])
        def nth(id): f = seller.find(id=id); return min(range(len(f)), key=lambda i: abs(f[i]['y'] - y))
        return nth
    def stock():
        inventory(); r = row('Sortme apple'); need(seller.ask('click', id='editIcon', nth=r('editIcon')).get('ok'), 'pencil'); time.sleep(0.6)
        seller.type('12', id='quantityField', nth=r('quantityField')); seller.shot('34-typed'); seller.ask('key', key=0x01000004, id='quantityField', nth=r('quantityField')); time.sleep(4)
        got = seller.listings()['Sortme apple'][1]['quantity']; need(got == 12, f'Enter saved {got}')
        r = row('Sortme apple'); seller.ask('click', id='editIcon', nth=r('editIcon')); time.sleep(0.6); r = row('Sortme apple')
        seller.type('', id='quantityField', nth=r('quantityField')); seller.ask('key', key=0x01000004, id='quantityField', nth=r('quantityField')); time.sleep(4); seller.shot('34-empty-enter')
        got = seller.listings()['Sortme apple'][1]['quantity']; need(got == 12, f'empty Enter saved {got}'); return {'after Enter': 12, 'after an empty Enter': got}
    check('34 stock on Enter', stock, both)
    def trash():
        seller.restart_window(); inventory(); before = sorted(seller.listings()); r = row('Sortme banana')
        need(seller.ask('click', id='removeButton', nth=r('removeButton')).get('ok'), 'trash'); time.sleep(1); seller.shot('35-asked'); need(seller.has('permanently remove this item?'), f'no question: {seller.texts()[-10:]}')
        seller.click(text='No', type='Button'); time.sleep(2); need(sorted(seller.listings()) == before, 'No removed something'); need(any(f['shown'] for f in seller.find(text='Sortme banana')), 'the row is gone')
        r = row('Sortme banana'); seller.ask('click', id='removeButton', nth=r('removeButton')); time.sleep(1); seller.click(text='Yes', type='Button'); time.sleep(5); seller.shot('35-removed')
        shown = [n for n in before if any(f['shown'] for f in seller.find(text=n))]; need(shown == [n for n in before if n != 'Sortme banana'], f'left on the page: {shown}')
        seller.restart_window(); inventory(); shown = [n for n in before if any(f['shown'] for f in seller.find(text=n))]; need('Sortme banana' not in shown and len(shown) == 3, f'after reopening: {shown}'); return {'left': shown}
    check('35 trash asks first', trash, both)
def slowcart():
    """five in stock, four wanted, and neroshopd takes 6 s to answer (the proxy in front of it waits). Main: only written down"""
    seed, seller, buyer = setup('seller', 'buyer'); both = (seller, buyer); rates(True); seller.sell('Lonely thing', '0.5'); buyer.search('Lonely', 1); time.sleep(3)
    key = seller.listings()['Lonely thing'][0]; new = not MODE.endswith('base'); SLOW, ERROR = NET / 'hold.slow', NET / 'hold.error'
    sys.path.insert(0, str(APP / 'pb')); from message_pb2 import DhtMessage
    reply = DhtMessage(); reply.error.code = 1; reply.error.message = 'Key not found'; reply = reply.SerializeToString().hex()
    def indexed():
        n = 0
        for path in buyer.home.glob('**/data.sqlite3'):
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30); n += db.execute('SELECT COUNT(*) FROM mappings WHERE key = ?', (key,)).fetchone()[0]; db.close()
        return n > 0
    def press(ask, shot):
        buyer.ev(f'quantityBox.value = {ask}', id='quantityBox'); t = time.time(); r = buyer.ask('click', text='Add to cart', type='Button'); need(r.get('ok'), str(r))
        until(lambda: buyer.find(id='titleBarCloseButton') or any('cart:' in x for x in buyer.texts()), 20, 'no answer', 0.2); took = round(time.time() - t, 1); time.sleep(0.5); buyer.shot(shot)
        o = {'took': took, 'says': [x for x in buyer.texts() if 'stock' in x.lower() and x != 'In stock' or 'cart:' in x], 'quantity': buyer.ev('quantityBox.value', id='quantityBox'), 'cart': [n for _, n in buyer.cart_rows()], 'in the index': indexed()}
        if buyer.find(id='titleBarCloseButton'): buyer.ok_box()
        return o
    buyer.restart_window() # in the first, small window the button is below the edge
    def ready(): until(lambda: any(f['shown'] and f['enabled'] for f in buyer.find(text='Add to cart', type='Button')), 20, 'no button', 0.3); time.sleep(1)
    def once(rep):
        def go():
            if new: # main cannot remove anything, so its cart has to stay empty here
                for k, v in list(dict(buyer.cart_rows()).items()): buyer.ev(f'User.removeFromCart("{k}", {v})', id='searchField')
            buyer.open_product('Lonely'); ready(); out = {}
            try: SLOW.write_text(f'{key} 6'); out['late'] = press(4, f'37-late-{rep}')
            finally: SLOW.unlink(missing_ok=True)
            say('LATE', rep, out['late']); time.sleep(3)
            if not new: return out
            out['again'] = press(4, f'37-again-{rep}'); say('AGAIN', rep, out['again'])
            if new:
                need(out['late']['says'] == ["Couldn't check the stock. Try again in a moment."] and out['late']['quantity'] == 4 and not out['late']['cart'], str(out))
                need(out['again']['cart'] == [4] and 'Added to cart: 4' in out['again']['says'], str(out))
            return out
        return go
    for rep in (1, 2, 3): check(f'37 late answer {rep}', once(rep), both)
    def not_found():
        if new:
            for k, v in list(dict(buyer.cart_rows()).items()): buyer.ev(f'User.removeFromCart("{k}", {v})', id='searchField')
        buyer.open_product('Lonely'); ready(); need(indexed(), 'not in the index')
        try: ERROR.write_text(f'{key} {reply}'); o = press(4, '38-error')
        finally: ERROR.unlink(missing_ok=True)
        time.sleep(2); o['in the index'] = indexed(); say('ERROR REPLY', o)
        if new: need(o['in the index'] and not o['cart'], str(o)); buyer.restart_window(); buyer.search('Lonely', 1); buyer.shot('38-still-found')
        return o
    check('38 seller offline keeps the listing', not_found, both)
try:
    {'slowcart': slowcart, 'slowcartbase': slowcart, 'forms': forms, 'chat': chat, 'orders': orders, 'trade': trade, 'cartbase': trade}[MODE]()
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
