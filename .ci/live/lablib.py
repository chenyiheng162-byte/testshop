#!/usr/bin/env python3
"""Product photos between two real neroshop windows: lab.py MODE APP_DIR OUT_DIR (root, Linux, throw-away machine).

MODE  windows      seller and buyer windows, stand-in for Tor: home, catalog, product page, bytes, JPEG, seller offline and back
      slow         one listing with three large PNGs on a 20 KiB/s link: all of them on the first try, leave and return
      slowcontrol  the same first page with the queue-time fix undone in the buyer's daemon (APP_DIR/noqueue): must fail
      tor          the same as windows over the REAL Tor network, the three large photos, then timed transfers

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
        option = s.option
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

