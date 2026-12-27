#!/usr/bin/env python3
"""Product photos between two real neroshop windows: lab.py MODE APP_DIR OUT_DIR (root, Linux, throw-away machine).

MODE  windows   seller and buyer windows, stand-in for Tor: home, catalog, product page, bytes, seller offline and back
      load      20 listings on one screen, with the transfer (APP_DIR/new) and without (APP_DIR/old = main)
      tor       the same as windows over the REAL Tor network, then timed transfers and an interrupted connection
      torload   the same as load over the real Tor network

Every person has a network namespace, a home directory, a screen, an own neroshopd and neroshop. A third neroshopd is
the only bootstrap node: its onion address replaces the public one in the programs, so nobody reaches the public network.
The programs are otherwise unchanged; driver.cpp (LD_PRELOAD) clicks them. In the fake modes /usr/bin/tor is ./faketor:
SIMULATED, no delays and no lost circuits."""
import base64, datetime, hashlib, json, os, pathlib, pty, random, re, secrets, signal, socket, sqlite3, struct, subprocess as sp, sys, threading, time, traceback, zlib

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, APP, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
TOR = MODE.startswith('tor')
LOOP, ROOT = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people')
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
R = {'mode': MODE, 'tor': 'real' if TOR else 'SIMULATED', 'steps': []}
running, shots, seed_onion = [], [0], ['']
(OUT / 'shots').mkdir(parents=True, exist_ok=True); LOOP.mkdir(exist_ok=True); ROOT.mkdir(parents=True, exist_ok=True)

def now(): return datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S.%f')[:10]
def say(*a): print(now(), *a, flush=True)
def save(): (OUT / 'result.json').write_text(json.dumps(R, indent=1))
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
        os.killpg(p.pid, signal.SIGTERM)
        try: p.wait(sec)
        except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()
def sha3(b): return hashlib.sha3_256(b).hexdigest()

# --- photos: coloured blocks with 6 bits of noise, so that PNG cannot make them much smaller. Real PNGs of a wanted size
def png(w, h, hue, seed):
    rnd = random.Random(seed); base = [tuple(min(190, max(0, c + rnd.randrange(-70, 71))) for c in hue) for _ in range(48)]
    table = [bytes(min(255, b + (n & 63)) for n in range(256)) for b in range(191)]
    raw = bytearray()
    for y in range(h):
        row = bytearray(); noise = rnd.randbytes(3 * w)
        for col in range(8):
            a, b = col * w // 8, (col + 1) * w // 8; color = base[min(5, y * 6 // h) * 8 + col]
            part = bytearray(noise[3 * a:3 * b])
            for k in range(3): part[k::3] = part[k::3].translate(table[color[k]])
            row += part
        raw.append(0); raw += row
    def chunk(t, d): return struct.pack('!I', len(d)) + t + d + struct.pack('!I', zlib.crc32(t + d))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + chunk(b'IEND', b'')
def photo(size, hue, seed):
    w = int((size / 0.8 / 3 * 4 / 3) ** .5)
    for _ in range(8):
        data = png(w, w * 3 // 4, hue, seed)
        if abs(len(data) - size) < size * .015: break
        w = max(16, int(w * (size / len(data)) ** .5))
    need(len(data) <= 2 * 1024 * 1024, 'photo too large'); return data

class Person:
    def __init__(s, name, screen=None, size='1100x800'):
        s.name, s.screen, s.sock, s.app, s.daemon, s.words, s.ipc, s.old, s.variant = name, screen, None, None, None, None, None, False, None
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        (s.home / 'root/pics').mkdir(); s.log = OUT / f'{name}-daemon.log'; s.log.touch(); s.mark = 0
        if TOR:
            r = sp.run(['docker', 'run', '-d', '--name', name, 'alpine:3.20', 'sleep', '100000'], capture_output=True, text=True); need(r.returncode == 0, r.stderr)
            s.pid = sp.run(['docker', 'inspect', '-f', '{{.State.Pid}}', name], capture_output=True, text=True).stdout.strip()
            for c in (['OUTPUT', '-d'], ['INPUT', '-s']): sp.run(s.ns('iptables', '-A', *c, '172.17.0.0/16', '-j', 'DROP'), check=True) # only through Tor
        else:
            sp.run(['ip', 'netns', 'add', name], check=True); sp.run(['ip', '-n', name, 'link', 'set', 'lo', 'up'], check=True)
        if screen:
            start(['Xvfb', screen, '-screen', '0', size + 'x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text('{}')
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n') # no public Monero node
    def ns(s, *c): return (['nsenter', '-t', s.pid, '-n'] if TOR else ['ip', 'netns', 'exec', s.name]) + [str(x) for x in c]
    def cmd(s, *c): return s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && cd /home/root && exec "$@"', 'sh', *c)
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(s.dir()), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def dir(s): return APP / (s.variant or ('old' if s.old else 'new'))
    def program(s, name):
        """a copy of the program in which the public bootstrap address is our own seed"""
        data = (s.dir() / name).read_bytes(); n = data.count(PUBLIC_ONION); need(n or name == 'neroshop', 'no bootstrap address in ' + name)
        d = s.home / s.dir().name; d.mkdir(exist_ok=True); f = d / name
        if not f.exists():
            f.write_bytes(data.replace(PUBLIC_ONION, seed_onion[0].encode())); f.chmod(0o755)
        return f'/home/{d.name}/{name}'
    def text(s):
        with open(s.log, 'rb') as f: f.seek(s.mark); return re.sub(r'\x1b\[[0-9;]*m', '', f.read().decode(errors='replace'))
    def listens(s, port): return f':{port} ' in sp.run(s.ns('ss', '-Hltn'), capture_output=True, text=True).stdout
    def start_daemon(s):
        s.mark = s.log.stat().st_size; m, f = pty.openpty(); program = s.program('neroshopd'); began = time.time()
        s.daemon = sp.Popen(s.cmd(program), stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, env={**os.environ, **s.env()}, start_new_session=True)
        running.append(s.daemon); os.close(f)
        def copy():
            buf = b''
            with open(s.log, 'ab', buffering=0) as o:
                while True:
                    try: b = os.read(m, 65536)
                    except OSError: return
                    if not b: return
                    *lines, buf = (buf + b).split(b'\n'); stamp = now().encode()
                    for l in lines: o.write(stamp + b' ' + re.sub(rb'[A-Za-z0-9~+/=-]{300,}', b'<long>', l.rstrip(b'\r')) + b'\n')
        threading.Thread(target=copy, daemon=True).start()
        def up():
            need(s.daemon.poll() is None, f'{s.name}: neroshopd exited: {s.text()[-800:]}')
            return '.onion' in s.text() and s.listens(50881) and (not s.screen or s.listens(50880))
        until(up, 180, f'{s.name}: neroshopd does not start')
        if s.screen: until(lambda: f'RECEIVED from {seed_onion[0]}' in s.text(), 300, f'{s.name}: the seed does not answer', 2) # the first one gets no peers yet
        R.setdefault('join_seconds', []).append([s.name, round(time.time() - began, 1)])
    def holder(s):
        """a local IPC connection; neroshopd lives as long as somebody is connected"""
        s.ipc = sp.Popen(s.ns('python3', HERE / 'ipc.py', APP / 'pb'), stdin=sp.PIPE, stdout=sp.PIPE, text=True, start_new_session=True)
        running.append(s.ipc); need('error' not in s.call('hold'), 'no IPC')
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
    def down(s):
        """closes the window; neroshopd notices that and ends by itself. Then waits until its port is free again"""
        s.close_window()
        if s.ipc: s.ipc.stdin.close(); s.ipc.wait(30); s.ipc = None
        if s.daemon:
            try: s.daemon.wait(90)
            except sp.TimeoutExpired: say(s.name, 'neroshopd still runs after 90 s'); R.setdefault('daemon_stayed', []).append(s.name); stop(s.daemon)
            s.daemon = None
        time.sleep(62)
    def new_window(s, meanwhile=lambda: None):
        """closes the window and opens a new one, with nothing in its memory; neroshopd keeps running, so it keeps the
        listings of others (it holds them in memory only, they would be gone after a restart)"""
        if not s.ipc: s.holder()
        s.close_window(); meanwhile(); s.open(); s.login()
    def up(s, login=True):
        s.start_daemon(); s.open()
        if login: s.login()
    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 1))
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
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.4)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok') and r['length'] == len(value), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def grab(s, path): sp.run(['import', '-display', s.screen, '-window', 'root', str(path)], check=True, timeout=120)
    def shot(s, what):
        shots[0] += 1; name = f'{MODE}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.7); s.grab(OUT / 'shots' / name)
        say(f'{s.name}: {what}'); R['steps'].append({'who': s.name, 'what': what, 'shot': name})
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
        s.click(id='loginButton'); s.wait(180, id='searchField'); time.sleep(3)
    # --- listings
    def sell(s, name, pictures):
        for i, data in enumerate(pictures): (s.home / f'root/pics/p{i}.png').write_bytes(data)
        s.click(id='shopButton'); s.click(text='Inventory', type='Button'); s.click(id='addProductButton'); s.wait(id='productNameField')
        s.type(name, id='productNameField'); s.click(id='currencyBox'); time.sleep(0.6); s.click(text='XMR')
        s.type('0.5', id='productPriceField')
        s.type('For testing: ' + name, id='productDescriptionEdit')
        for i in range(len(pictures)):
            f = s.reveal(id='chooseFileButton') # the row; the later slots are to the right of the first
            for _ in range(10): # well inside the dialog, a button at its edge does not get the click
                f = s.find(id='chooseFileButton')[0]
                if f['y'] < f['window_h'] - 220: break
                s.ask('wheel', x=185, y=400, delta=-120, id='chooseFileButton'); time.sleep(0.6)
            need(s.ask('click', id='chooseFileButton', nth=i).get('ok'), f'choose file {i}'); time.sleep(1)
            r = s.ask('file', value=f'/home/root/pics/p{i}.png'); need(r.get('ok'), f'file dialog: {r}'); time.sleep(1.5)
            until(lambda: s.find(id='chooseFileButton')[i]['enabled'], 60, 'photo not prepared', 0.5)
        option = next(t for t in ('Finalize', 'Multisig', 'Escrow') if s.find(text=t, type='CheckBox'))
        for t in (option, 'Monero', 'Shipping', 'Standard'): # the dialog unchecks all of them after each listing
            if not s.reveal(text=t, type='CheckBox').get('checked'): s.click(text=t, type='CheckBox')
        s.reveal(id='listProductButton'); s.click(id='listProductButton')
        until(lambda: not s.find(id='productNameField'), 90, 'the item window did not close: ' + str(s.texts())[:600]); time.sleep(1.5)
    def listings(s):
        """name -> (key, image records) as our neroshopd has them"""
        out = {}
        for path in s.home.glob('**/data.sqlite3'):
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
            for key, value in db.execute('SELECT key, value FROM hash_table'):
                try: v = json.loads(value)
                except (ValueError, TypeError): continue
                if isinstance(v, dict) and v.get('metadata') == 'listing': out[v['product']['name']] = (key, v['product'].get('images', []))
            db.close()
        return out
    # --- looking
    def sel(s): return {'id': 'productImage'} if s.old else {'type': 'ListingImage'} # main has plain Images
    def main_photo(s): return [f for f in s.pictures()[0] if not 191 <= f['w'] <= 193] # not the 192 px ones of the list
    def pictures(s):
        """the photos on screen: (large ones, the small gallery of the product page), both in driver order"""
        all_ = [dict(f, nth=i) for i, f in enumerate(s.find(**s.sel()))]
        return [f for f in all_ if f['w'] > 120], [f for f in all_ if f['w'] <= 120]
    def search(s, word, count, sec=300):
        s.type(word, id='searchField'); began = time.time(); s.ask('click', id='searchButton')
        until(lambda: len(s.pictures()[0]) >= count and any(f'(Results: {count})' in t for t in s.texts()), sec, f'{count} results for {word}: {s.texts()[:8]}', 0.1)
        return began, round(time.time() - began, 2)
    def ready(s, pick, sec, began=None, ping=None):
        """waits until all of pick() are loaded or failed: (seconds, statuses)"""
        began = began or time.time()
        while True:
            t = time.time(); found = pick(); took = time.time() - t
            if ping is not None: ping.append(took)
            states = [f['status'] for f in found]
            if (states and all(x in (1, 3) for x in states)) or time.time() - began > sec: return round(time.time() - began, 2), states
            time.sleep(0.2)
    def back(s): s.click(id='backButton', nth=0) if s.find(id='backButton') else s.click(has='Back', type='Button')

def rmse(a, b):
    r = sp.run(['compare', '-metric', 'RMSE', str(a), str(b), 'null:'], capture_output=True, text=True)
    m = re.search(r'\(([0-9.e-]+)\)', r.stderr); need(m, 'compare: ' + r.stderr); return float(m[1])
def on_screen(p, item, original, label):
    """cuts the painted photo out of a screenshot and compares it with the seller's file, scaled the same way"""
    sw, sh, w, h = item['sw'], item['sh'], item['w'], item['h']; k = min(w / sw, h / sh)
    pw, ph = round(sw * k), round(sh * k); x, y = round(item['sx'] + (w - pw) / 2), round(item['sy'] + (h - ph) / 2)
    screen, cut, ref = OUT / 'screen.png', OUT / f'cut-{label}.png', OUT / f'ref-{label}.png'; p.grab(screen)
    sp.run(['convert', str(screen), '-crop', f'{pw}x{ph}+{x}+{y}', '+repage', str(cut)], check=True)
    sp.run(['convert', str(original), '-resize', f'{pw}x{ph}!', str(ref)], check=True)
    d = rmse(cut, ref); screen.unlink(); return {'painted': f'{pw}x{ph}', 'file': f'{sw}x{sh}', 'rmse': d}

def make_onion(person):
    """a new onion address for the seed"""
    hs = person.cfg / 'tor/hidden_service'; hs.parent.mkdir(parents=True, exist_ok=True)
    if TOR:
        p = sp.Popen(['tor', '-f', '/nonexistent', '--ignore-missing-torrc', '--DisableNetwork', '1', '--SocksPort', '0',
                      '--DataDirectory', str(person.home / 'onion-tmp'), '--HiddenServiceDir', str(hs), '--HiddenServicePort', '50881 127.0.0.1:50881'], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
        until(lambda: (hs / 'hostname').exists() and (hs / 'hostname').read_text().strip(), 60, 'no onion address'); p.terminate(); p.wait(30)
    else:
        hs.mkdir(mode=0o700); (hs / 'hostname').write_text(base64.b32encode(os.urandom(35)).decode().lower() + '.onion\n')
    seed_onion[0] = (hs / 'hostname').read_text().strip(); need(len(seed_onion[0]) == len(PUBLIC_ONION), 'onion length')

def key_of(listing, r): return f"image:{listing}:{r['size']}:{r['piece_size']}:" + ':'.join(r['pieces'])

def setup(screen_size='1100x800', extra=()):
    seed = Person('seed'); make_onion(seed); seed.start_daemon(); say('seed node runs', seed_onion[0][:12])
    people = [Person(n, f':{11 + i}', screen_size) for i, n in enumerate(('seller', 'buyer') + extra)]
    return people

SIZES = [('Tinybox', 100_000, (170, 40, 40)), ('Midbox', 500_000, (40, 150, 40)), ('Bigbox', 1_900_000, (40, 60, 180))]

def check(name, f):
    """one scenario; a failure is recorded and the next one still runs"""
    say('=== ', name)
    try: R[name] = f(); R.setdefault('passed', []).append(name)
    except Exception as e:
        R.setdefault('failed', []).append([name, str(e)[:500]]); say('FAILED', name, e); traceback.print_exc()
        for p in people:
            try:
                if p.app: p.shot('failed-' + name)
            except Exception: pass
    save()

def node_view(person, mine):
    """what a node has of the listings: the records it can give out by itself, and the rows of its search index"""
    view = {'records': {name: person.call('record', key=key)['found'] for name, (key, _) in mine.items()}}
    for path in person.home.glob('**/data.sqlite3'):
        db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
        view['index_rows'] = db.execute("SELECT COUNT(*) FROM mappings WHERE content = 'listing'").fetchone()[0]; db.close()
    return view

def windows():
    seller, buyer, other = people
    data = {n: photo(size, hue, n) for n, size, hue in SIZES}
    seller.up(login=False); seller.register()
    # the buyer is online while the seller lists, so that its node keeps the records (the pictures are never among them)
    buyer.up(login=False); buyer.register()
    other.up(login=False); other.register(); other.sell('Lonelybox', [photo(100_000, (170, 130, 20), 'lonely')])
    for n, _, _ in SIZES: seller.sell(f'{n} item', [data[n]]); say('listed', n)
    seller.sell('Photomug set', [data['Tinybox'], data['Midbox'], data['Bigbox']]); say('listed Photomug'); seller.shot('inventory')
    mine = seller.listings(); need(len(mine) == 4, f'seller has {sorted(mine)}')
    R['photos'] = {n: {'bytes': len(d), 'sha3': sha3(d)} for n, d in data.items()}
    for n in data: # published bytes are the file we made (a PNG without metadata is not changed)
        (OUT / f'{n}.png').write_bytes(data[n]); need(mine[f'{n} item'][1][0]['name'] == sha3(data[n]) + '.png', 'published other bytes: ' + n)
    buyer.down(); buyer.up(); buyer.ask('resize', w=1100, h=1150) # a new window has no photo in its memory
    def home():
        until(lambda: len(buyer.pictures()[0]) >= 4, 120, 'the home page does not show the four listings')
        sec, states = buyer.ready(lambda: buyer.pictures()[0], 240); buyer.shot('home')
        need(states and all(x == 1 for x in states), f'home: {states}'); return {'photos': len(states), 'ready_after_s': sec}
    check('home', home)
    def first_after_restart():
        """the buyer's neroshopd has just started: the page must get its photo without being opened again"""
        out = []
        for n, _, _ in SIZES:
            buyer.down(); buyer.up(); buyer.ask('resize', w=1100, h=1150)
            buyer.search(n, 1); buyer.click(type='ListingImage', nth=0); buyer.wait(text='Add to cart')
            began, seen = time.time(), []
            while True:
                found = buyer.pictures()[0]; st = found[0]['status'] if found else 0
                if not seen or seen[-1][1] != st: seen.append([round(time.time() - began, 1), st])
                if st == 1 or time.time() - began > 180: break
                time.sleep(0.2)
            out.append({'photo': n, 'shown': st == 1, 'after_s': seen[-1][0], 'statuses': seen}); say('first after restart', out[-1]); R['first_partial'] = out; buyer.shot('first-after-restart-' + n)
        need(all(x['shown'] for x in out), f'not shown without reopening: {out}'); return out
    check('first_after_restart', first_after_restart)
    def catalog():
        began, found = buyer.search('item', 3)
        sec, states = buyer.ready(lambda: buyer.pictures()[0], 240, began); buyer.shot('catalog')
        need(states == [1, 1, 1], f'catalog: {states}'); return {'results_s': found, 'all_photos_s': sec}
    check('catalog', catalog)
    def product():
        out = []
        for n, _, _ in SIZES:
            buyer.search(n, 1); buyer.click(type='ListingImage', nth=0); buyer.wait(text='Add to cart')
            sec, states = buyer.ready(lambda: buyer.pictures()[0], 240); need(states == [1], f'product {n}: {states}'); time.sleep(1); buyer.shot('product-' + n)
            out.append({'photo': n, 'ready_s': sec, **on_screen(buyer, buyer.pictures()[0][0], OUT / f'{n}.png', n)})
        return out
    check('product_pages', product)
    def gallery():
        buyer.search('Photomug', 1); buyer.click(type='ListingImage', nth=0); buyer.wait(text='Add to cart')
        sec, states = buyer.ready(lambda: buyer.pictures()[0] + buyer.pictures()[1], 240); buyer.shot('gallery'); need(states == [1] * 4, f'gallery: {states}')
        out = {'all_ready_s': sec, 'clicked': []}
        for i, (n, _, _) in enumerate(SIZES):
            thumb = buyer.pictures()[1][i]; need(buyer.ask('click', type='ListingImage', nth=thumb['nth']).get('ok'), 'click thumbnail'); time.sleep(1.5)
            buyer.ready(lambda: buyer.pictures()[0], 240); main = buyer.pictures()[0][0]; buyer.shot(f'gallery-{n}')
            shown = on_screen(buyer, main, OUT / f'{n}.png', f'gallery-{n}')
            shown['control_other_photo_rmse'] = rmse(OUT / f'cut-gallery-{n}.png', control(n, shown['painted']))
            out['clicked'].append({'photo': n, **shown})
        return out
    def control(n, size):
        other = OUT / f'{SIZES[(1 + [x[0] for x in SIZES].index(n)) % 3][0]}.png'; f = OUT / f'control-{n}.png'
        sp.run(['convert', str(other), '-resize', size + '!', str(f)], check=True); return f
    check('gallery', gallery)
    def same_bytes():
        """the buyer's neroshopd hands the window exactly the seller's file"""
        buyer.holder(); out = []
        for n, _, _ in SIZES:
            listing, images = mine[f'{n} item']; got = buyer.call('get', key=key_of(listing, images[0]))
            out.append({'photo': n, 'bytes': got.get('size'), 'sha3_equal': got.get('sha') == sha3(data[n]), 'seconds': got['seconds']})
            need(got.get('sha') == sha3(data[n]), f'{n}: {got}')
        need(not [p for p in buyer.home.glob('**/listings/*/*') if p.is_file()], 'the buyer has copies on disk')
        buyer.ipc.stdin.close(); buyer.ipc.wait(30); buyer.ipc = None; return out
    check('same_bytes', same_bytes)
    def product_page(word):
        """search, then click the only result; returns the time of that click"""
        buyer.search(word, 1); t = time.time(); buyer.ask('click', nth=0, **buyer.sel()); buyer.wait(text='Add to cart'); time.sleep(0.6); return t
    everything = lambda: buyer.pictures()[0] + buyer.pictures()[1]
    def offline():
        ping, out = [], {}
        buyer.new_window(); buyer.ask('resize', w=1100, h=1150)
        buyer.search('Photomug', 1); buyer.ready(lambda: buyer.pictures()[0], 240) # the list has loaded the first photo only
        seller.down(); say('seller is gone')
        t = product_page('Photomug'); out['page_open_s'] = round(time.time() - t, 2); buyer.shot('offline-product')
        out['states_at_open'] = [f['status'] for f in everything()]
        thumb = buyer.pictures()[1][1]; buyer.ask('click', type='ListingImage', nth=thumb['nth']); time.sleep(0.5); buyer.shot('offline-placeholder')
        out['big_view_of_unseen_photo'] = buyer.pictures()[0][0]['status']
        need(out['big_view_of_unseen_photo'] != 1, 'a photo of the offline seller that was never loaded is shown')
        # another seller, while the two requests to the one who is gone are still running
        t2 = product_page('Lonelybox'); sec, states = buyer.ready(buyer.main_photo, 400, t2, ping); buyer.shot('other-seller-while-one-is-gone')
        out['other_sellers_photo_s'], out['other_sellers_photo_status'] = sec, states
        product_page('Photomug'); sec, states = buyer.ready(everything, 400, t, ping)
        out.update(all_given_up_after_s=sec, final_statuses=states, longest_ui_answer_s=round(max(ping), 3), ui_answers=len(ping)); buyer.shot('offline-gave-up')
        t = time.time(); buyer.back(); until(lambda: not buyer.find(text='Add to cart'), 30, 'back does not work', 0.1); out['back_s'] = round(time.time() - t, 2)
        seller.up(login=False); t = time.time(); tries = 0
        while True:
            tries += 1; began = product_page('Photomug'); sec, states = buyer.ready(everything, 300, began)
            if states == [1] * 4: break
            need(time.time() - t < 420, f'seller is back but the buyer still sees {states} after {tries} visits')
            buyer.back(); time.sleep(10)
        out.update(back_online_to_photos_s=round(time.time() - t, 1), page_visits=tries, last_visit_s=sec); buyer.shot('seller-back')
        return out
    check('seller_offline_and_back', offline)
    def new_window_while_offline():
        """what main does with the listing itself: only the seller has the record, the others have the search index"""
        if not seller.app: seller.up(login=False)
        if not buyer.ipc: buyer.holder()
        out = {}; buyer.close_window(); seller.down(); buyer.open(); buyer.login()
        out['buyer_node'] = node_view(buyer, mine)
        buyer.type('Photomug', id='searchField'); buyer.ask('click', id='searchButton'); time.sleep(45)
        out['results_line_after_45_s'] = [t for t in buyer.texts() if 'Results' in t]; buyer.shot('new-window-seller-offline')
        seller.up(login=False); return out
    check('new_window_while_offline', new_window_while_offline)
    def retry_without_reopening():
        """the seller comes back while the page with its placeholders stays open: nobody clicks anything"""
        if not seller.app: seller.up(login=False)
        buyer.new_window(); buyer.ask('resize', w=1100, h=1150)
        buyer.search('Photomug', 1); buyer.ready(lambda: buyer.pictures()[0], 240)
        seller.down(); buyer.ask('click', nth=0, **buyer.sel()); buyer.wait(text='Add to cart')
        until(lambda: 3 in [f['status'] for f in everything()], 240, 'no placeholder while the seller is gone', 0.2); buyer.shot('retry-placeholder')
        t = time.time(); seller.up(login=False)
        until(lambda: [f['status'] for f in everything()] == [1] * 4, 240, f"placeholders stay: {[f['status'] for f in everything()]}", 0.5)
        buyer.shot('retry-shown'); return {'seller_start_to_all_photos_s': round(time.time() - t, 1)}
    if not TOR: check('retry_without_reopening', retry_without_reopening)
    if not seller.app: seller.up(login=False) # after a failure, the transfers still need the seller
    if not buyer.app: buyer.up()
    if TOR: transfers(seller, buyer, mine, data)

# --- timed transfers over real Tor
CHUNK = re.compile(r'^(\d\d):(\d\d):(\d\d\.\d) .*RECEIVED from (\S+?):\d+ \((\d+) bytes\)', re.M)
def big_replies(text): return [int(h) * 3600 + int(m) * 60 + float(s) for h, m, s, _, n in CHUNK.findall(text) if int(n) > 8000]
def fetch(buyer, key, want):
    mark = len(buyer.text()); got = buyer.call('get', key=key); log = buyer.text()[mark:]; times = big_replies(log)
    r = {'at': now(), 'seconds': got['seconds'], 'ok': got.get('sha') == want, 'chunks_received': len(times),
         'longest_gap_s': round(max((b - a for a, b in zip(times, times[1:])), default=0), 1)}
    if not r['ok']:
        r['answer'] = got.get('error') or f"{got.get('size')} bytes"
        r['log'] = [l[:220] for l in log.splitlines() if re.search(r'fail|No answer|closed|error|timed? ?out|Dead', l, re.I)][-6:]
        r['reason'] = ('stopped after some chunks' if r['chunks_received'] else 'no chunk arrived')
    return r
def transfers(seller, buyer, mine, data):
    items = [(n, key_of(mine[f'{n} item'][0], mine[f'{n} item'][1][0]), sha3(data[n]), len(data[n])) for n, _, _ in SIZES]
    def warm():
        if not buyer.ipc: buyer.holder()
        buyer.close_window(); time.sleep(5); out = []
        for n, key, want, size in items: fetch(buyer, key, want) # open the circuit
        for i in range(5):
            for n, key, want, size in items:
                r = {'photo': n, 'bytes': size, 'round': i + 1, **fetch(buyer, key, want)}; out.append(r); say('warm', r['photo'], r['seconds'], r['ok']); R['warm_partial'] = out; save()
        return out
    check('warm', warm)
    def cold():
        out = []
        for i in range(5):
            buyer.down(); buyer.start_daemon(); buyer.holder()
            first = time.time(); tries = 0; n, key, want, size = items[i % 3]
            while True:
                tries += 1; r = fetch(buyer, key, want)
                if r['ok'] or time.time() - first > 300: break
                time.sleep(5)
            r = {'photo': n, 'bytes': size, 'round': i + 1, 'first_after_restart': True, 'attempts': tries, 'until_photo_s': round(time.time() - first, 1), **r}; out.append(r); say('cold', n, r['until_photo_s'], r['ok'], tries); R['cold_partial'] = out; save()
            for j in (1, 2):
                n, key, want, size = items[(i + j) % 3]
                r = {'photo': n, 'bytes': size, 'round': i + 1, 'first_after_restart': False, **fetch(buyer, key, want)}; out.append(r); say('cold', n, r['seconds'], r['ok']); save()
        return out
    check('after_restart', cold)
    def cut(who, on):
        for c, d in (('OUTPUT', '-o'), ('INPUT', '-i')): sp.run(who.ns('iptables', '-I' if on else '-D', c, d, 'eth0', '-j', 'DROP'), check=True)
    def interrupted():
        out = []; n, key, want, size = items[2]
        for who, seconds in ((buyer, 8), (buyer, 8), (buyer, 30), (seller, 30), (buyer, 180)):
            need(buyer.daemon.poll() is None and seller.daemon.poll() is None, 'a daemon exited')
            fetch(buyer, key, want); mark = len(buyer.text()); result = {}
            t = threading.Thread(target=lambda: result.update(fetch(buyer, key, want))); t.start()
            end = time.time() + 40
            while len(big_replies(buyer.text()[mark:])) < 3 and t.is_alive() and time.time() < end: time.sleep(0.05)
            before = len(big_replies(buyer.text()[mark:])); cut(who, True); say('cut', who.name, seconds); time.sleep(seconds); cut(who, False); t.join()
            after = time.time(); tries = []
            while time.time() - after < 420:
                r = fetch(buyer, key, want); tries.append({k: r.get(k) for k in ('seconds', 'ok', 'reason')})
                if r['ok']: break
                time.sleep(5)
            out.append({'cut': who.name, 'seconds_cut': seconds, 'chunks_before_cut': before, 'interrupted_fetch': result,
                        'restored_to_photo_s': round(time.time() - after, 1) if tries and tries[-1]['ok'] else None, 'attempts_after': tries})
            say('after cut', out[-1]['restored_to_photo_s'], len(tries)); R['interrupt_partial'] = out; save()
        return out
    check('interrupted', interrupted)
    def six_at_once():
        """six requests on six connections, like a gallery without the limit of two in the window"""
        out = []; extra = []
        for i in range(6):
            p = sp.Popen(buyer.ns('python3', HERE / 'ipc.py', APP / 'pb'), stdin=sp.PIPE, stdout=sp.PIPE, text=True, start_new_session=True); running.append(p); extra.append(p)
        for n, key, want, size in items:
            began = time.time()
            for p in extra: p.stdin.write(json.dumps({'do': 'get', 'key': key}) + '\n'); p.stdin.flush()
            got = [json.loads(p.stdout.readline()) for p in extra]
            out.append({'photo': n, 'ok': sum(g.get('sha') == want for g in got), 'of': 6, 'all_done_s': round(time.time() - began, 1), 'seconds': [g['seconds'] for g in got]})
        for p in extra: p.stdin.close()
        return out
    check('six_at_once', six_at_once)

def load():
    seller, buyer, other = people
    buyer.up(login=False); buyer.register() # stays online while the sellers list, so that its node keeps the records
    other.up(login=False); other.register(); other.sell('Lonelylamp', [photo(100_000, (160, 120, 30), 'lamp')])
    seller.up(login=False); seller.register()
    for i in range(20): seller.sell(f'Snapbox {i:02}', [photo(100_000, (60 + i * 6, 60, 200 - i * 7), i)]); say('listed', i)
    for i in range(6): seller.sell(f'Filler {i}', [photo(20_000, (90, 90, 90), 100 + i)]) # the home page shows the newest six
    time.sleep(20); mine = {**seller.listings(), **other.listings()}; R['listings'] = len(mine); buyer.holder(); buyer.close_window()
    R['buyer_node'] = node_view(buyer, mine); say('buyer node', R['buyer_node']['index_rows'], sum(R['buyer_node']['records'].values()), 'of', len(mine))
    def run(old, seller_online, immediately, rep):
        buyer.old = old; buyer.open(); buyer.login()
        need(buyer.ask('resize', w=1100, h=3100).get('ok'), 'resize'); time.sleep(3)
        r = {'window': 'main, no transfer' if old else 'with transfer', 'seller': 'online' if seller_online else 'offline', 'product_opened': 'while loading' if immediately else 'after the list finished', 'rep': rep}
        ping = []; began, r['search_s'] = buyer.search('Snapbox', 20); large = lambda: buyer.pictures()[0]
        r['photos_on_screen'] = len(large())
        if not immediately:
            r['all_photos_done_s'], states = buyer.ready(large, 600, began, ping); r['loaded'] = states.count(1); buyer.shot(f"twenty-{'old' if old else 'new'}-{r['seller']}")
        else:
            r['loaded_at_click'] = [f['status'] for f in large()].count(1)
        def open_first():
            t = time.time(); buyer.ask('click', nth=0, **buyer.sel()); buyer.wait(text='Add to cart'); shown = round(time.time() - t, 2); time.sleep(0.6); return t, shown
        t, r['open_product_s'] = open_first()
        r['product_photo_done_s'], states = buyer.ready(buyer.main_photo, 600, t, ping); r['product_photo_loaded'] = states.count(1)
        _, r['search_again_s'] = buyer.search('Lonelylamp', 1); t, r['open_other_s'] = open_first()
        r['other_sellers_photo_done_s'], states = buyer.ready(buyer.main_photo, 600, t, ping); r['other_sellers_photo_loaded'] = states.count(1)
        if immediately and not old: buyer.shot(f"other-seller-{r['seller']}")
        r['longest_ui_answer_s'] = round(max(ping, default=0), 3)
        buyer.close_window(); time.sleep(5); say(json.dumps(r)); return r
    rows = R['rows'] = []
    for rep in range(1, 4):
        for old, immediately in ((True, False), (False, False), (True, True), (False, True)):
            check(f"{'old' if old else 'new'}-{'now' if immediately else 'later'}-{rep}", lambda: rows.append(run(old, True, immediately, rep)) or rows[-1])
            if buyer.app: buyer.close_window()

def slow():
    """every connection carries 20 KiB/s (SIMULATED): this build against the first version of the transfer (APP_DIR/orig)"""
    seller, buyer, other = people
    data = {n: photo(size, hue, n) for n, size, hue in SIZES}
    buyer.up(login=False); buyer.register(); seller.up(login=False); seller.register()
    for n, _, _ in SIZES: seller.sell(f'{n} item', [data[n]]); say('listed', n)
    three = [photo(1_900_000, hue, 'triple%d' % i) for i, hue in enumerate(((150, 40, 150), (40, 150, 150), (150, 150, 40)))]
    seller.sell('Triplephoto set', three); say('listed Triplephoto')
    mine = seller.listings(); out = R['slow'] = []
    for variant in ('orig', 'new'):
        (LOOP / 'rate').unlink(missing_ok=True); buyer.down(); buyer.variant = None if variant == 'new' else variant; buyer.up()
        buyer.search('item', 3); buyer.holder(); buyer.close_window(); time.sleep(10) # the node has the listings, the window has no photo
        (LOOP / 'rate').write_text('20480')
        for n, _, _ in SIZES:
            listing, images = mine[f'{n} item']; got = buyer.call('get', key=key_of(listing, images[0]))
            out.append({'version': variant, 'photo': n, 'bytes': len(data[n]), 'ok': got.get('sha') == sha3(data[n]), 'seconds': got['seconds']}); say('slow', out[-1]); save()
            time.sleep(15)
    buyer.open(); buyer.login(); buyer.ask('resize', w=1100, h=1150); buyer.search('Bigbox', 1); buyer.click(type='ListingImage', nth=0); buyer.wait(text='Add to cart')
    began = time.time(); shown = until(lambda: [f for f in buyer.pictures()[0] if f['status'] == 1], 400, 'the window does not show the large photo')
    R['slow_window_s'] = round(time.time() - began, 1); buyer.shot('slow-large-photo')
    time.sleep(20)
    # a product with three large photos of one seller: they are downloaded one after the other
    buyer.new_window(); buyer.ask('resize', w=1100, h=1150); buyer.search('Triplephoto', 1); buyer.click(type='ListingImage', nth=0); buyer.wait(text='Add to cart')
    began, seen = time.time(), []
    while time.time() - began < 900:
        big, small = buyer.pictures(); st = [f['status'] for f in big + small]
        if not seen or seen[-1][1] != st: seen.append([round(time.time() - began, 1), st]); say('triple', seen[-1]); R['triple'] = seen; save()
        if len(st) == 4 and all(x == 1 for x in st): break
        time.sleep(1)
    R['triple_end_s'] = round(time.time() - began, 1); buyer.shot('slow-three-photos')
    R['triple_log'] = [l[:200] for l in buyer.text().splitlines() if 'No answer' in l or 'timed out' in l][-8:]
    (LOOP / 'rate').unlink(missing_ok=True)
    need(all(x['ok'] for x in out if x['version'] == 'new'), f'slow link: {out}')

people = []
def main():
    if not TOR:
        need(sp.run(['ip', 'route'], capture_output=True, text=True).returncode == 0, 'ip')
    if MODE == 'slow': people.extend(setup('1100x1200', ('other',))); slow()
    elif MODE.endswith('load'): people.extend(setup('1100x3200', ('other',))); load()
    else: people.extend(setup('1100x1200', ('other',))); windows()

code = 0
try:
    main(); code = 1 if R.get('failed') else 0
except Exception as e:
    traceback.print_exc(); R['error'] = str(e)[:800]; code = 1
    for p in people:
        try:
            if p.app: p.shot('error')
        except Exception: pass
finally:
    save()
    for p in reversed(running): # only what this script started
        try: stop(p, 5)
        except Exception: pass
    print('RESULT', json.dumps({k: v for k, v in R.items() if k not in ('steps', 'warm_partial', 'cold_partial', 'interrupt_partial')}), flush=True)
sys.exit(code)
