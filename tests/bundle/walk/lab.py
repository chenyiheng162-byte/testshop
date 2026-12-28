#!/usr/bin/env python3
"""Run one isolated Xvfb walk: lab.py MODE base|new APP_DIR OUT_DIR.

Adapted from the bundle walk. Each node only has loopback. The private seed
uses a different executable name so GUI process discovery cannot see it as
a local daemon. No Monero synchronization or external Tor is needed.
"""
import base64, datetime, json, os, pathlib, pty, re, secrets, signal, socket, sqlite3, subprocess as sp, sys, threading, time, traceback

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
MODE, VARIANT = sys.argv[1:3]
APP, OUT = (pathlib.Path(x).resolve() for x in sys.argv[3:5])
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, NET = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), pathlib.Path('/srv/net')
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
R = {'mode': MODE, 'app': VARIANT, 'expected': [], 'results': [], 'steps': [], 'passed': [], 'failed': []}
running, screens, nodes, shots, seed_onion = [], [], [], [0], ['']
current = None
for d in (OUT / 'shots', LOOP, ROOT, NET): d.mkdir(parents=True, exist_ok=True)

def say(*a): print(datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)
def need(ok, what):
    if not ok: raise RuntimeError(what)
    return ok
class WaitExpired(RuntimeError):
    pass

class Stalled(TimeoutError):
    pass

def until(f, sec, what, step=1.0, *, stall=False):
    end = time.monotonic() + sec
    while True:
        r = f()
        if r: return r
        if time.monotonic() >= end:
            raise (Stalled if stall else WaitExpired)(what)
        time.sleep(step)
def start(cmd, log, env=None):
    p = sp.Popen([str(c) for c in cmd], stdin=sp.DEVNULL, stdout=open(OUT / log, 'ab'), stderr=sp.STDOUT, env={**os.environ, **(env or {})}, start_new_session=True)
    running.append(p); return p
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
        nodes.append(s)
        if screen:
            start(s.ns(sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on'), 'rates.log')
            start(['Xvfb', screen, '-screen', '0', '1200x1000x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            screens.append(s)
            s.conf()
            (s.home / 'root/neroshop/wallet').mkdir(parents=True)
            sp.run(['convert', '-size', '200x150', 'xc:steelblue', '-fill', 'white', '-draw',
                    'circle 100,75 100,40', str(s.home / 'root/pics/p.png')], check=True, timeout=10)
    def conf(s):
        """neroshop.conf as the settings window writes it; no public Monero node"""
        text = '[monero]\ndaemon\\auto_sync=false\n'
        (s.cfg / 'neroshop.conf').write_text(text)
    def ns(s, *c): return ['ip', 'netns', 'exec', s.name] + [str(x) for x in c]
    def cmd(s, *c, cwd='/home/root'): return s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && mount --bind {NET}/hosts /etc/hosts && cd {cwd} && exec "$@"', 'sh', *c)
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(APP), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def program(s, name):
        """a copy of the program in which the public bootstrap address is our own seed"""
        if (s.home / name).exists(): return f'/home/{name}'
        data = (APP / name).read_bytes(); n = data.count(PUBLIC_ONION); need(n or name == 'neroshop', 'no bootstrap address in ' + name)
        if not s.screen: name = 'seed-node'
        f = s.home / name
        need(seed_onion[0] and seed_onion[0].encode() != PUBLIC_ONION, 'private seed missing')
        f.write_bytes(data.replace(PUBLIC_ONION, seed_onion[0].encode()))
        f.chmod(0o755)
        return f'/home/{name}'
    def text(s):
        with open(s.log, 'rb') as f: f.seek(s.mark); return re.sub(r'\x1b\[[0-9;]*m', '', f.read().decode(errors='replace'))
    def listens(s, port): return f':{port} ' in sp.run(s.ns('ss', '-Hltn'), capture_output=True, text=True, check=True, timeout=5).stdout
    def start_daemon(s, *args):
        s.mark = s.log.stat().st_size
        m, f = pty.openpty()
        program = s.program('neroshopd')
        s.daemon = sp.Popen(s.cmd(program, *args), stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, env={**os.environ, **s.env()}, start_new_session=True)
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
    def open(s, cwd='/home'):
        s.program('neroshopd')
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True); program = s.program('neroshop')
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so', f'CLICK_SOCKET={path}', program, cwd=cwd), f'{s.name}-gui.log',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
        def join():
            if s.app.poll() is not None: raise WindowGone(f'GUI exited with {s.app.returncode}')
            s.sock = socket.socket(socket.AF_UNIX)
            s.sock.settimeout(100)
            try:
                s.sock.connect(str(path))
            except (FileNotFoundError, ConnectionRefusedError):
                s.sock.close()
                return False
            return True
        until(join, 90, f'{s.name}: window did not open', stall=True)
        s.buf = b''
        s.wait(45, id='newUserButton')
        until(lambda: s.ev('DaemonManager.daemonConnected', id='newUserButton'), 65, 'no GUI connection', .25, stall=True)
    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        return s.answer()
    def answer(s):
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20)
            if not b: raise WindowGone(f'GUI disconnected ({s.app.poll()})')
            s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def ev(s, expr, **q):
        r = s.ask('eval', expr=expr, **q); need(r.get('ok'), f'{s.name}: eval {expr} {q}: {r}'); return r.get('value')
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 0))
    def has(s, part): return any(part in t for t in s.texts())
    def wait(s, sec=25, enabled=False, **q): return until(lambda: [f for f in s.find(**q) if f['enabled'] or not enabled], sec, f'{s.name}: {q} not on the screen', 0.3)
    def reveal(s, **q):
        for _ in range(65):
            f = s.wait(**q)[q.get('nth', 0)]
            if f['whole'] and f['shown']:
                time.sleep(0.25); g = s.wait(**q)[q.get('nth', 0)]
                if g['y'] == f['y']: return g
                continue
            r = s.ask('wheel', **q)
            need(r.get('ok'), f'cannot reveal {q}: {r}')
            time.sleep(.22)
        raise RuntimeError(f'{s.name}: cannot scroll to {q}')
    def click(s, sec=25, **q):
        s.wait(sec, enabled=True, **q); s.reveal(**q); r = s.ask('click', **q)
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.5)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok'), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def shot(s, what):
        shots[0] += 1; name = f'{MODE}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(.35)
        sp.run(['import', '-display', s.screen, '-window', 'root', str(OUT / 'shots' / name)], check=True, timeout=12)
        say(f'{s.name}: shot {what}'); R['steps'].append({'who': s.name, 'what': what, 'shot': name, 'step': current})
    def generate(s):
        s.password = password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
    def register(s):
        s.generate()
        s.click(id='registerButton')
        s.wait(120, id='walletButton')
        time.sleep(3)
    # --- selling
    def new_item(s):
        if not s.find(id='addProductButton'):
            s.click(id='shopButton')
            s.click(text='Inventory', type='Button')
        s.click(id='addProductButton')
        s.wait(id='productNameField')
    def pick(s, box, value):
        """a combo box by its own list: open it and click the entry"""
        if s.wait(id=box)[0]['currentText'] == value: return
        s.click(id=box)
        time.sleep(.4)
        s.click(id='ciChoice', text=value)
        need(s.wait(id=box)[0]['currentText'] == value, 'choice ' + value)
    def photo_picker(s):
        s.click(id='chooseFileButton', nth=0)
        time.sleep(.5)
    def file(s, path):
        r = s.ask('file', value=path)
        need(r.get('ok'), f'file dialog: {r}')
        time.sleep(1)
    def fill(s, name, price):
        s.type(name, id='productNameField')
        s.pick('ciCurrency', 'XMR')
        s.type(price, id='productPriceField')
        s.type('5', id='productQuantityField')
        s.type('For testing: ' + name, id='productDescriptionEdit')
        s.photo_picker()
        s.file('/home/root/pics/p.png')
        until(lambda: s.find(id='ciPreview')[0]['status'] == 1, 15, 'photo not decoded', .25)
        option = next(t for t in ('Finalize', 'Multisig', 'Escrow') if s.find(text=t, type='CheckBox'))
        for t in (option, 'Monero', 'Shipping', 'Standard'):
            if not s.reveal(text=t, type='CheckBox').get('checked'): s.click(text=t, type='CheckBox')
    def publish(s): s.click(id='listProductButton')
    def closed(s): until(lambda: not s.find(id='productNameField'), 90, 'the item window did not close: ' + str(s.texts())[:600]); time.sleep(1.5)
    def sell(s, name, price):
        s.new_item(); s.fill(name, price); s.publish(); s.closed(); say(s.name, 'listed', name)
    # --- data of the programs, read only
    def records(s, metadata):
        out = {}
        for path in s.home.glob('**/data.sqlite3'):
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
            try:
                # The daemon creates hash_table lazily on the first successful store.
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hash_table'").fetchone():
                    continue
                for key, value in db.execute('SELECT key, value FROM hash_table'):
                    try: v = json.loads(value)
                    except (ValueError, TypeError): continue
                    if isinstance(v, dict) and v.get('metadata') == metadata: out[key] = v
            finally:
                db.close()
        return out
    def listings(s): return {v['product']['name']: (k, v) for k, v in s.records('listing').items()}
    # --- looking
    def search(s, word, count, sec=240):
        def go():
            s.type(word, id='searchField')
            s.click(id='searchButton')
            end = time.monotonic() + 8
            while time.monotonic() < end:
                if s.has(f'(Results: {count})'): return True
                time.sleep(0.5)
        until(go, sec, f'{count} results for {word}: {s.texts()[:8]}'); time.sleep(1)

def prepare():
    (NET / 'hosts').write_text('127.0.0.1 localhost\n127.0.0.1 api.coinmarketcap.com\n')
    sp.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-subj', '/CN=api.coinmarketcap.com',
            '-addext', 'subjectAltName=DNS:api.coinmarketcap.com', '-keyout', str(NET / 'key.pem'), '-out', str(NET / 'cert.pem')], check=True, capture_output=True)
    pathlib.Path('/usr/local/share/ca-certificates/stack13.crt').write_bytes((NET / 'cert.pem').read_bytes())
    sp.run(['update-ca-certificates'], check=True, capture_output=True)
    start([sys.executable, HERE / 'rates.py', NET / 'cert.pem', NET / 'key.pem', NET / 'rates.on', LOOP / 'api.coinmarketca-443'], 'rates.log')

def prepare_seed():
    prepare()
    seed = Person('seed'); hs = seed.cfg / 'tor/hidden_service'; hs.parent.mkdir(parents=True, exist_ok=True); hs.mkdir(mode=0o700)
    (hs / 'hostname').write_text(base64.b32encode(os.urandom(35)).decode().lower() + '.onion\n')
    seed_onion[0] = (hs / 'hostname').read_text().strip(); need(len(seed_onion[0]) == len(PUBLIC_ONION), 'onion length')
    seed.start_daemon(); say('seed node runs')
    rates(True)
    return seed


class WindowGone(Exception):
    pass


class Regression(Exception):
    """The action ran, but the visible or persisted result was wrong."""


def save():
    temp = OUT / 'result.tmp'
    temp.write_text(json.dumps(R, ensure_ascii=False, indent=2, default=str))
    temp.replace(OUT / 'result.json')


def record(name, error=None, expected=False):
    status = 'PASS' if error is None else 'FAIL'
    R['results'].append({'name': name, 'status': status, 'error': error, 'expected': expected})
    if expected: R['expected'].append(name)
    if error is None: R['passed'].append(name)
    else: R['failed'].append([name, error])
    save()


def check(name, p, action, seconds=120, *, risky=False, compare=True):
    """Only a measured regression or an explicitly scoped main hang is nonfatal."""
    global current
    current = name
    say('===', name)
    fault, expected = None, False
    signal.alarm(seconds)
    try:
        R[name] = action()
    except Regression as e:
        fault, expected = str(e), compare and VARIANT == 'base'
    except (WindowGone, ConnectionError, TimeoutError, sp.TimeoutExpired) as e:
        # The driver connection dies on a crash, including during otherwise safe actions.
        expected = compare and VARIANT == 'base' and (risky or isinstance(e, (WindowGone, ConnectionError)))
        fault = ('主线：卡住 ' if expected else '') + repr(e)
        traceback.print_exc()
    except Exception as e:
        fault = repr(e)
        traceback.print_exc()
    finally:
        signal.alarm(0)
    try:
        p.shot(name.split()[0] + ('-failed' if fault else '-after'))
    except Exception as e:
        fault, expected = f'{fault or ""} screenshot: {e}', False
    record(name, fault, expected)
    current = None
    return fault is None


def deadline(*_):
    raise TimeoutError('step deadline')


def finish():
    signal.alarm(0)
    # Detached daemons and their Tor children can outlive the GUI process group.
    for node in nodes:
        try:
            for pid in sp.check_output(['ip', 'netns', 'pids', node.name], timeout=5).split():
                try: os.kill(int(pid), signal.SIGKILL)
                except ProcessLookupError: pass
        except Exception as e:
            record('namespace cleanup ' + node.name, repr(e))
    for proc in reversed(running):
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    save()
    for result in R['results']:
        say('RESULT', result['status'], result['name'], (result['error'] or '').replace('\n', ' '),
            '[expected on main]' if result['expected'] else '')
    return int(not R['results'] or any(row['status'] == 'FAIL' and not row['expected'] for row in R['results']))


def smoke():
    p = Person('seller', ':11')

    def launch():
        p.start_daemon()
        p.open()
        need(p.ev('DaemonManager.daemonConnected', id='newUserButton'), 'no GUI connection')
        return 'connected'

    def publish():
        p.register()
        p.sell('Orbit sample', '0.5')
        return until(lambda: p.listings().get('Orbit sample'), 20, 'listing missing from disk')[0]

    def search():
        p.search('Orbit', 1)
        rows = [f['text'] for f in p.find(id='productNameText') if f['shown']]
        need(rows == ['Orbit sample'], f'unexpected search rows: {rows}')
        return rows

    if check('01 launch', p, launch, 360, compare=False):
        if check('02 publish', p, publish, 210, compare=False):
            check('03 search', p, search, 150, compare=False)


RUNS = {'smoke': smoke}

if __name__ == '__main__':
    signal.signal(signal.SIGALRM, deadline)
    try:
        signal.alarm(480)
        need(VARIANT in ('new', 'base') and MODE in RUNS, 'unknown walk')
        need(pathlib.Path('/usr/bin/tor').read_bytes() == (HERE / 'faketor').read_bytes(), 'unexpected Tor binary')
        seed = prepare_seed()
        RUNS[MODE]()
    except Exception as exc:
        signal.alarm(0)
        traceback.print_exc()
        for person in screens:
            try: person.shot('setup-error')
            except Exception: traceback.print_exc()
        record('setup', repr(exc))
    finally:
        code = finish()
    sys.exit(code)
