#!/usr/bin/env python3
"""Product-page subset of neroshop 251358a9 tests/photos_tor/lab.py.
Usage: lab.py tor|slow|thumbs-* APP_DIR OUT_DIR, inside the isolated Ubuntu lab.
Every mode uses a private seed. Only slow uses simulated circuits.
"""
import base64, datetime, hashlib, json, os, pathlib, pty, random, re, secrets, signal, socket, sqlite3, struct, subprocess as sp, sys, threading, time, traceback, zlib

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, APP, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
THUMBS = MODE.startswith('thumbs-')
TOR = MODE == 'tor' or THUMBS
LOOP, ROOT = pathlib.Path('/tmp/loop'), pathlib.Path('/tmp/people')
PREFIX = OUT.parent.name + '-'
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
        s.safe_to_capture = False  # never archive the registration or seed recovery screen
        s.name, s.screen, s.sock, s.app, s.daemon, s.words, s.ipc = name, screen, None, None, None, None, None
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        (s.home / 'root/pics').mkdir(); s.log = OUT / f'{name}-daemon.log'; s.log.touch(); s.mark = 0
        if TOR:
            r = sp.run(['docker', 'run', '-d', '--pull=never', '--name', PREFIX + name, 'alpine:3.20', 'sleep', '100000'], capture_output=True, text=True); need(r.returncode == 0, r.stderr)
            s.pid = sp.run(['docker', 'inspect', '-f', '{{.State.Pid}}', PREFIX + name], capture_output=True, text=True).stdout.strip()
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
    def dir(s): return APP / ('old' if MODE == 'thumbs-old-' + s.name else 'new')
    def launch(s, name):
        env = []
        preload = []
        if name == 'neroshop': preload.append(str(APP / 'driver.so'))
        if THUMBS and s.name == 'buyer':
            preload.append(str(APP / 'observe.so'))
            env.append(f'PHOTO_TRACE={LOOP}/{name}.trace')
        if preload: env.append('LD_PRELOAD=' + ':'.join(preload))
        return s.cmd('env', *env, s.program(name)) if env else s.cmd(s.program(name))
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
        s.mark = s.log.stat().st_size; m, f = pty.openpty(); program = s.launch('neroshopd'); began = time.time()
        s.daemon = sp.Popen(program, stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, env={**os.environ, **s.env()}, start_new_session=True)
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
        s.safe_to_capture = False
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True); program = s.launch('neroshop')
        s.app = start(program, f'{s.name}-gui.log',
            {**s.env(), 'CLICK_SOCKET': str(path), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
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
        return OUT / 'shots' / name
    def register(s):
        s.safe_to_capture = False
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
        s.click(id='registerButton'); s.wait(120, id='walletButton'); time.sleep(3)
        s.safe_to_capture = True
    def login(s):
        s.safe_to_capture = False
        s.click(id='restoreFromSeedButton'); s.type(s.words, id='seedInput'); s.type('1', id='walletRestoreHeightField')
        s.click(id='loginButton'); s.wait(180, id='searchField'); time.sleep(3)
        s.safe_to_capture = True
    # --- listings
    def sell(s, name, pictures):
        ext = ['png' if d[:4] == b'\x89PNG' else 'jpg' for d in pictures]
        for i, data in enumerate(pictures): (s.home / f'root/pics/p{i}.{ext[i]}').write_bytes(data)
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
            r = s.ask('file', value=f'/home/root/pics/p{i}.{ext[i]}'); need(r.get('ok'), f'file dialog: {r}'); time.sleep(1.5)
            until(lambda: s.find(id='chooseFileButton')[i]['enabled'], 60, 'photo not prepared', 0.5)
        option = next(t for t in ('Finalize', 'Multisig', 'Escrow') if s.find(text=t, type='CheckBox'))
        for t in (option, 'Monero', 'Shipping', 'Standard'): # the dialog unchecks all of them after each listing
            if not s.reveal(text=t, type='CheckBox').get('checked'): s.click(text=t, type='CheckBox')
        s.reveal(id='listProductButton'); s.click(id='listProductButton')
        until(lambda: not s.find(id='productNameField'), 90, 'the item window did not close: ' + str(s.texts())[:600]); time.sleep(1.5)
    def listings(s, products=False):
        """name -> (key, image records) as our neroshopd has them"""
        out = {}
        for path in s.home.glob('**/data.sqlite3'):
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
            for key, value in db.execute('SELECT key, value FROM hash_table'):
                try: v = json.loads(value)
                except (ValueError, TypeError): continue
                if isinstance(v, dict) and v.get('metadata') == 'listing': out[v['product']['name']] = (key, v['product'] if products else v['product'].get('images', []))
            db.close()
        return out
    # --- looking
    def pictures(s):
        """the photos on screen: (large ones, the small gallery of the product page), both in driver order"""
        all_ = [dict(f, nth=i) for i, f in enumerate(s.find(type='ListingImage'))]
        return [f for f in all_ if f['w'] > 120], [f for f in all_ if f['w'] <= 120]
    def open_card(s):
        # Both versions have the same catalog geometry and click target.
        def visible_card():
            cards = s.find(id='productImage')
            visible = [i for i, f in enumerate(cards) if f['shown'] and 191 <= f['w'] <= 193]
            return visible if len(visible) == 1 else None
        visible = until(visible_card, 120, 'expected one visible catalog card', 0.2)
        s.click(id='productImage', nth=visible[0])
        s.wait(120, text='Add to cart')
        s.wait(30, type='ListingImage')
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
def on_screen(p, item, original, label, screen=None):
    """cuts the painted photo out of a screenshot and compares it with the seller's file, scaled the same way"""
    sw, sh, w, h = item['sw'], item['sh'], item['w'], item['h']
    # CardImage requests a square sourceSize even for a rectangular JPEG.
    if screen is None:  # original gallery checks
        k = min(w / sw, h / sh)
        pw, ph = round(sw * k), round(sh * k)
    else:
        pw, ph = round(item['pw']), round(item['ph'])
    need(pw > 0 and ph > 0, 'no painted image')
    x, y = round(item['sx'] + (w - pw) / 2), round(item['sy'] + (h - ph) / 2)
    cut, ref = OUT / f'cut-{label}.png', OUT / f'ref-{label}.png'
    if screen is None:
        screen = OUT / f'screen-{label}.png'
        p.grab(screen)
    sp.run(['convert', str(screen), '-crop', f'{pw}x{ph}+{x}+{y}', '+repage', str(cut)], check=True)
    sp.run(['convert', str(original), '-resize', f'{pw}x{ph}!', str(ref)], check=True)
    d = rmse(cut, ref); return {'painted': f'{pw}x{ph}', 'file': f'{sw}x{sh}', 'rmse': d}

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

def check(name, f):
    """one scenario; a failure is recorded and the next one still runs"""
    say('=== ', name)
    try: R[name] = f(); R.setdefault('passed', []).append(name)
    except Exception as e:
        R.setdefault('failed', []).append([name, str(e)[:500]]); say('FAILED', name, e); traceback.print_exc()
        for p in people:
            try:
                if p.app and p.safe_to_capture: p.shot('failed-' + name)
            except Exception: pass
    save()

def jpeg_with_location(size):
    """a JPEG that carries an EXIF segment; publishing has to remove it"""
    src, dst = OUT / 'jpeg-src.png', OUT / 'jpeg-src.jpg'
    src.write_bytes(photo(size, (150, 90, 160), 'jpeg'))
    sp.run(['convert', str(src), '-quality', '92', str(dst)], check=True)
    data = dst.read_bytes(); exif = b'Exif\0\0MM\0*\0\0\0\x08\0\0\0\0\0\0SECRET-GPS-MARK'
    data = data[:2] + b'\xff\xe1' + struct.pack('!H', len(exif) + 2) + exif + data[2:]
    src.unlink(); dst.unlink(); return data

def blocks(data): return (len(data) + 96 * 1024 - 1) // (96 * 1024)

def watch(p, sec):
    """the four places of a product page with three photos (large, then three small): when each got its photo, and
    whether any of them ever showed an error. Ends when every place has had one or the other"""
    began, ready, failed, last = time.time(), {}, {}, None
    while time.time() - began < sec:
        found = p.pictures()[0] + p.pictures()[1]; t = round(time.time() - began, 1)
        states = [f['status'] for f in found]
        if states != last: say('statuses', t, states); last = states
        if len(found) == 4:
            for i, x in enumerate(states):
                if x == 1: ready.setdefault(i, t)
                if x == 3: failed.setdefault(i, t)
            if all(i in ready or i in failed for i in range(4)): break
        time.sleep(0.5)
    return {'ready_s': ready, 'error_s': failed, 'final': last}

def all_shown(r): return len(r['ready_s']) == 4 and not r['error_s'] and r['final'] == [1] * 4

def open_trio(p):
    p.type('Trio', id='searchField')
    need(p.ask('click', id='searchButton').get('ok'), 'search button')
    try:
        p.open_card()
    except Exception:
        say('search state at failure', p.texts()[:12], p.find(id='productImage'))
        raise

def click_through(p, names):
    """clicks each small photo and compares what is painted large with the seller's file"""
    out = []
    for i, n in enumerate(names):
        thumb = p.pictures()[1][i]; need(p.ask('click', type='ListingImage', nth=thumb['nth']).get('ok'), 'click thumbnail'); time.sleep(3)
        p.ready(lambda: p.pictures()[0], 240); p.shot(f'trio-{n}')
        shown = on_screen(p, p.pictures()[0][0], OUT / f'{n}.png', n)
        other = OUT / f'other-{n}.png'; sp.run(['convert', str(OUT / f'{names[i - 1]}.png'), '-resize', shown['painted'] + '!', str(other)], check=True)
        shown['other_photo_rmse'] = rmse(OUT / f'cut-{n}.png', other)
        need(shown['rmse'] < 0.1, f'{n} is painted wrong: {shown}'); out.append({'photo': n, **shown}); say('painted', out[-1])
    return out

TRIO = [('Trio1', (170, 40, 40)), ('Trio2', (40, 150, 40)), ('Trio3', (40, 60, 180))]
def sell_trio(seller):
    data = [photo(1_900_000, hue, n) for n, hue in TRIO]
    seller.sell('Trio set', data); say('listed Trio')
    for (n, _), d in zip(TRIO, data): (OUT / f'{n}.png').write_bytes(d)
    R['trio_bytes'] = [len(d) for d in data]; return data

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
def tor():
    seller, buyer = people
    buyer.up(login=False); buyer.register()
    seller.up(login=False); seller.register()
    photos = sell_trio(seller)
    seller.sell('Jpegbox photo', [jpeg_with_location(1_900_000)])
    mine = seller.listings()
    need(len(mine) == 2, f'seller has {sorted(mine)}')
    key, records = mine['Trio set']
    need(len(records) == 3, 'missing Trio photos')
    items = []
    for record, data, (name, _) in zip(records, photos, TRIO):
        need(record['name'] == sha3(data) + '.png', 'published PNG changed')
        items.append((name, key_of(key, record), sha3(data), len(data)))
    key, records = mine['Jpegbox photo']
    record = records[0]
    stored = list(seller.home.glob('**/listings/' + key + '/' + record['name']))
    need(len(stored) == 1, 'missing published JPEG')
    jpeg = stored[0].read_bytes()
    need(record['name'] == sha3(jpeg) + '.jpg' and b'SECRET-GPS-MARK' not in jpeg
         and b'Exif' not in jpeg, 'published JPEG mismatch')
    items.append(('JPEG', key_of(key, record), sha3(jpeg), len(jpeg)))
    def three_large():
        buyer.ask('resize', w=1100, h=1150)
        open_trio(buyer)
        r = watch(buyer, 480); buyer.shot('trio-first-open'); R['trio_partial'] = r
        need(all_shown(r), f'three large photos: {r}')
        r['painted'] = click_through(buyer, [n for n, _ in TRIO])
        return r
    check('three_large_first_open', three_large)
    buyer.holder(); buyer.close_window(); time.sleep(5)
    def hashes():
        out = []
        for n, key, want, size in items:
            r = fetch(buyer, key, want)
            if not r['ok']: # the product page asks again, so do the same once and keep both results
                out.append({'photo': n, 'first_try': True, **r}); r = fetch(buyer, key, want)
            out.append({'photo': n, **r})
        R['photo_tries'] = len(out)
        need(all(r['ok'] for r in out if not r.get('first_try')), f'hash mismatch: {out}')
        return out
    check('png_jpeg', hashes)
    def six_at_once():
        """Six parallel IPC clients, outside the GUI cache."""
        out = []; extra = []
        for i in range(6):
            p = sp.Popen(buyer.ns('python3', HERE / 'ipc.py', APP / 'pb'), stdin=sp.PIPE, stdout=sp.PIPE, text=True, start_new_session=True); running.append(p); extra.append(p)
        for n, key, want, size in items:
            began = time.time()
            for p in extra: p.stdin.write(json.dumps({'do': 'get', 'key': key}) + '\n'); p.stdin.flush()
            got = [json.loads(p.stdout.readline()) for p in extra]
            out.append({'photo': n, 'ok': sum(g.get('sha') == want for g in got), 'of': 6, 'all_done_s': round(time.time() - began, 1), 'seconds': [g['seconds'] for g in got]})
        for p in extra: p.stdin.close()
        need(all(x['ok'] == x['of'] for x in out), f'six at once: {out}')
        return out
    check('six_at_once', six_at_once)
    def after_restart():
        buyer.down(); buyer.start_daemon(); buyer.holder()
        n, key, want, _ = items[-1]
        attempts = []
        def first():
            r = fetch(buyer, key, want); attempts.append(r)
            return r['ok']
        until(first, 240, 'no JPEG after restart', 5)
        return attempts
    check('after_restart', after_restart)

def slow():
    """20 KiB/s in each direction on each simulated connection."""
    seller, buyer = people
    # Keep the exact large-block count specific to the product page.
    with (buyer.cfg / 'neroshop.conf').open('a') as config:
        config.write('[catalog]\nload_thumbnails=false\n')
    buyer.up(login=False); buyer.register(); seller.up(login=False); seller.register()
    data = sell_trio(seller); mine = seller.listings(); need(len(mine) == 1, f'seller has {sorted(mine)}')
    buyer.holder(); buyer.close_window(); time.sleep(10) # the node has the listing, the window has no photo
    (LOOP / 'rate').write_text('20480')
    names = [n for n, _ in TRIO]; expected = sum(blocks(d) for d in data)
    def fresh():
        buyer.open(); buyer.login(); buyer.ask('resize', w=1100, h=1150)
    def first_open():
        mark = len(buyer.text()); began = time.time(); fresh(); open_trio(buyer)
        r = watch(buyer, 900); buyer.shot('slow-first-open'); time.sleep(3)
        r.update(seconds_from_window_start=round(time.time() - began, 1), blocks_received=len(big_replies(buyer.text()[mark:])), blocks_of_three_photos=expected)
        R['first_open_partial'] = r
        need(all_shown(r), f'not all on the first try: {r}')
        need(r['blocks_received'] == expected, f'every photo once: {r}')
        r['painted'] = click_through(buyer, names); return r
    check('three_large_first_open', first_open)
    def leave_and_return():
        buyer.close_window(); time.sleep(5); mark = len(buyer.text()); fresh()
        got = lambda: len(big_replies(buyer.text()[mark:]))
        open_trio(buyer)
        until(lambda: got() >= blocks(data[0]) + 5, 600, 'the second photo never started', 0.5)
        buyer.shot('leave-mid-transfer'); at_leave = got(); buyer.back(); time.sleep(10); after_10 = got()
        time.sleep(60); after_70 = got(); buyer.shot('left-page')
        r = {'blocks_at_leave': at_leave, 'blocks_10_s_later': after_10, 'blocks_70_s_later': after_70, 'blocks_of_three_photos': expected}
        say('left', r); R['leave_partial'] = r
        need(after_70 == after_10 and after_10 <= at_leave + 2, f'the download goes on after leaving: {r}')
        buyer.open_card()
        r['return'] = watch(buyer, 900); buyer.shot('returned')
        need(all_shown(r['return']), f'after returning: {r}'); return r
    check('leave_and_return', leave_and_return)
    (LOOP / 'rate').unlink(missing_ok=True)

people = []
def main():
    if not TOR:
        need(sp.run(['ip', 'route'], capture_output=True, text=True).returncode == 0, 'ip')
    if THUMBS:
        import thumbs
        need(MODE in thumbs.MODES, 'mode')
        people.extend(setup('1100x1600'))
        check('thumbs', lambda: thumbs.run(sys.modules[__name__]))
        return {'thumbs'}
    need(MODE in ('slow', 'tor'), 'mode')
    people.extend(setup('1100x1200'))
    if TOR:
        tor()
        return {'three_large_first_open', 'png_jpeg', 'six_at_once', 'after_restart'}
    slow()
    return {'three_large_first_open', 'leave_and_return'}

code = 0
try:
    save()
    required = main()
    need(set(R.get('passed', [])) == required and not R.get('failed'), 'missing or failed scenarios')
except Exception as e:
    traceback.print_exc(); R['error'] = str(e)[:800]; code = 1
    for p in people:
        try:
            if p.app and p.safe_to_capture: p.shot('error')
        except Exception: pass
finally:
    save()
    for p in reversed(running): # only what this script started
        try: stop(p, 5)
        except Exception: pass
    if THUMBS:
        for path in LOOP.glob('neroshop*.trace'):
            (OUT / path.name).write_bytes(path.read_bytes())
    print('RESULT', json.dumps({k: v for k, v in R.items() if k not in ('steps', 'warm_partial', 'cold_partial', 'interrupt_partial', 'first_open_partial', 'trio_partial', 'leave_partial')}), flush=True)
sys.exit(code)
