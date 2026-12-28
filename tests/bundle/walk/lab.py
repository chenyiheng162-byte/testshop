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
    def holder(s):
        """a local IPC connection; neroshopd lives as long as somebody is connected"""
        s.ipc = sp.Popen(s.ns(sys.executable, HERE / 'ipc.py', APP / 'pb'), stdin=sp.PIPE, stdout=sp.PIPE, text=True, start_new_session=True)
        running.append(s.ipc); need('error' not in s.call('hold'), 'no IPC')
    def call(s, do, **q):
        s.ipc.stdin.write(json.dumps({'do': do, **q}) + '\n'); s.ipc.stdin.flush(); return json.loads(s.ipc.stdout.readline())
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
    def key(s, id, key, **q):
        need(s.ask('key', id=id, key=key, **q).get('ok'), 'key for ' + id)
        time.sleep(.5)
    def field(s, id): return s.wait(id=id)[0]['text']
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
    def ok_box(s): s.click(id='titleBarCloseButton'); time.sleep(0.5)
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
    def open_product(s, word):
        s.search(word, 1); s.click(id='productImage', nth=0); s.wait(text='Add to cart'); time.sleep(1.5)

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


def account(name='seller', register=True):
    p = Person(name, f':{11 + len(screens)}')
    p.start_daemon()
    p.holder()
    p.open()
    if register: p.register()
    return p


def profile():
    seller = account()
    buyer = account('buyer')
    seller.sell('Private sample', '0.5')
    buyer.open_product('Private')
    buyer.click(id='sellerNameText')
    buyer.wait(text='Message', type='Button')
    until(lambda: buyer.ev('!!userModel.public_key', id='profilePage'), 15, 'missing seller profile')
    return seller, buyer


class WindowGone(Exception):
    pass


class Regression(Exception):
    """The action ran, but the visible or persisted result was wrong."""


def expect(ok, detail):
    if not ok:
        raise Regression(str(detail))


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


def wallet_page(p):
    # Funds checks for a daemon connection. Exercise the page's initial reads
    # offline in the real stack, without ever pressing Transfer.
    p.ev('pageStack.pushPage("qrc:/qml/pages/subpages/WalletPage.qml")', id='settingsButton')
    p.wait(id='balanceTxColumn')
    time.sleep(.6)


def themes():
    p = account()
    p.sell('Palette sample', '0.5')

    def inspect(theme):
        p.click(id='settingsButton')
        p.pick('ciTheme', theme)
        p.click(id='closeButton')
        p.click(id='neroshopLogoImageButton')
        p.reveal(id='ciBadge')
        p.shot(theme + '-home')
        light = theme == 'DefaultLight'
        colors = {}

        def color(item):
            colors[item] = p.ev('String(color).toLowerCase()', id=item)

        color('ciKnob')
        color('ciBadge')
        p.search('Palette', 1)
        p.wait(id='ciReviews')
        color('ciReviews')
        p.shot(theme + '-grid')
        p.click(id='productImage')
        p.wait(id='stockStatusText')
        time.sleep(.7)
        p.reveal(id='sellerNameText')
        need(p.ask('hover', id='settingsButton').get('ok'), 'move away from seller')
        time.sleep(.3)
        color('sellerNameText')
        color('stockStatusText')
        p.shot(theme + '-product')
        need(p.ask('hover', id='sellerNameText').get('ok'), 'hover seller')
        time.sleep(.4)
        colors['hover'] = p.ev('String(color).toLowerCase()', id='sellerNameText')
        p.shot(theme + '-hover')
        p.ev('settingsDialog.showCurrencySign = true', id='settingsButton')
        wallet_page(p)
        color('balanceUnlockedCurrencySign')
        color('balanceLockedCurrencySign')
        p.shot(theme + '-wallet')
        p.new_item()
        p.reveal(id='productMessageArea')
        color('productMessageArea')
        p.shot(theme + '-warning')
        p.click(id='cancelButton')
        wanted = {'ciKnob': '#39304f' if light else '#ffc408',
                  'ciReviews': '#001677' if light else '#8fa4ff',
                  'sellerNameText': '#001677' if light else '#8fa4ff',
                  'stockStatusText': '#000000' if light else '#8fbc8f',
                  'hover': '#000000' if light else '#ffffff',
                  'balanceLockedCurrencySign': '#000000' if light else '#ffffff',
                  'balanceUnlockedCurrencySign': '#000000' if light else '#ffffff',
                  'productMessageArea': '#404040' if light else '#ffd700'}
        if light: wanted['ciBadge'] = '#39304f'
        expect(all(colors[k] == v for k, v in wanted.items()), colors)
        return colors

    for index, theme in enumerate(('DefaultLight', 'PurpleDust', 'DefaultDark'), 1):
        check(f'{index:02} {theme}', p, lambda: inspect(theme), 145)


def info():
    _, p = profile()
    p.click(id='userInfoTabButton')
    p.wait(id='userInfoTabItem')

    def fixture(field, value):
        # Use the real page bindings with a record older/longer than a new CI account.
        p.ev('(function(){var copy = JSON.parse(JSON.stringify(userModel)); copy.' + field
             + ' = ' + json.dumps(value) + '; profilePage.userModel = copy})()', id='profilePage')
        time.sleep(.6)

    def age():
        created = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=401, hours=2)
        fixture('created_at', created.strftime('%Y-%m-%dT%H:%M:%SZ'))
        row = p.reveal(has='Account age:')
        expect(row['text'] == 'Account age: 401 days old', row['text'])
        return row['text']

    def scroll():
        fixture('display_name', 'Long profile line\n' * 42 + 'End of biography')
        p.shot('05-profile-top')
        need(not p.wait(id='ciLastLine')[0]['whole'], 'fixture fits without scrolling')
        box = p.wait(id='userInfoTabItem')[0]
        for _ in range(30):
            need(p.ask('wheel', id='userInfoTabItem', x=box['x'], y=box['y'], delta=-480).get('ok'), 'wheel')
            time.sleep(.18)
            if p.find(id='ciLastLine')[0]['whole']: break
        time.sleep(.6)
        bottom = p.ev('children[0].contentY > 0 && children[0].atYEnd', id='userInfoTabItem')
        last = p.find(id='ciLastLine')[0]
        expect(bottom and last['shown'] and last['whole'], 'last profile line not reachable')
        return last['text']

    check('04 account age across a year', p, age)
    check('05 long profile scrolls to last line', p, scroll)


def message():
    p = account(register=False)

    def scroll():
        body = 'Read the full notice.\n' * 40 + 'END OF NOTICE'
        p.ev('(function(){ messageBox.text = ' + json.dumps(body) + '; messageBox.open() })()',
             id='settingsButton')
        area = p.wait(id='messageBoxTextScrollView')[0]
        need(p.field('messageBoxTextArea').endswith('END OF NOTICE'), 'notice was truncated')
        p.shot('06-notice-top')
        for _ in range(32):
            p.ask('wheel', id='messageBoxTextScrollView', x=area['x'], y=area['y'], delta=-480)
            time.sleep(.18)
            if p.ev('contentItem.contentY > 0 && contentItem.atYEnd', id='messageBoxTextScrollView'): break
        time.sleep(.6)
        bottom = p.ev('contentItem.contentY > 0 && contentItem.atYEnd && height > 0',
                      id='messageBoxTextScrollView')
        last = p.ev('''(function(){var r = positionToRectangle(length);
            var y = messageBoxTextArea.mapToItem(messageBoxTextScrollView, r.x, r.y).y;
            return y >= -1 && y + r.height <= messageBoxTextScrollView.height + 2})()''',
                    id='messageBoxTextArea')
        close = p.find(text='Close', type='Button')
        expect(bottom and last and close and close[0]['whole'],
               {'scrolled': bottom, 'last_line_visible': last})
        return 'last line and Close visible'

    check('06 long message box', p, scroll)


def wallet():
    p = account()
    wallet_page(p)
    p.click(text='Send', type='Button')

    def recipient():
        item = p.wait(id='addRecipientButton')[0]
        label = p.ev('contentItem.contentHeight', id='addRecipientButton')
        expect(label > 0 and item['h'] and abs(item['h'] - label - 30) < 1,
               {'height': item['h'], 'label': label})
        p.reveal(id='addRecipientButton')
        before = len(p.find(id='addressField'))
        p.click(id='addRecipientButton')
        rows = len(p.find(id='addressField'))
        expect(rows == before + 1,
               {'height': item['h'], 'label': label, 'rows': rows})
        return {'height': item['h'], 'label': label}

    def password():
        # Trigger the wallet's own password popup, without requiring synced funds.
        show = 'walletPasswordSendPrompt.open()'
        p.ev(show, id='balanceTxColumn')
        p.type('throwaway', id='ciPromptEdit', edit=1)
        need(p.find(id='ciPromptEdit', edit=1)[0]['text'] == 'throwaway', 'prompt not filled')
        p.shot('08-filled')
        need(p.ask('close', id='ciPromptEdit', edit=1).get('ok'), 'native close')
        until(lambda: not p.find(id='ciPromptEdit'), 6, 'window still visible', .15)
        cleared = p.ev('walletPasswordSendPrompt.editAt(1).text.length === 0', id='balanceTxColumn')
        p.ev(show, id='balanceTxColumn')
        expect(cleared and not p.wait(id='ciPromptEdit', edit=1)[0]['text'], 'password survived window close')
        return 'empty on close and reopen'

    check('07 recipient label and click', p, recipient)
    check('08 clear password on native window close', p, password, risky=True)


def photos():
    p = account()
    p.new_item()
    pics = p.home / 'root/pics'
    (pics / 'bad.png').write_bytes(b'not a PNG file')
    (pics / 'empty.png').touch()
    (pics / 'large.png').write_bytes((pics / 'p.png').read_bytes() + bytes(3 * 1024 * 1024))
    sp.run(['convert', '-size', '2001x200', 'xc:orange', str(pics / 'wide.png')], check=True, timeout=10)

    def choose(name):
        p.photo_picker()
        p.file('/home/root/pics/' + name + '.png')
        return p.find(id='ciPreview')[0]

    def invalid(name, warning):
        initial = choose('p')
        need(initial['status'] == 1, 'control image failed to load')
        p.shot(name + '-original')
        result = choose(name)
        warned = p.has(warning)
        p.shot(name + '-selected')
        if p.find(id='titleBarCloseButton'): p.ok_box()
        expect(warned and result['status'] == 1 and result['source'] == initial['source'],
               {'warning': warned, 'preview': result['source'], 'status': result['status']})
        return warning

    for step, name, warning in (
        ('09', 'bad', "Couldn't read the image dimensions"),
        ('10', 'empty', "Couldn't read the image file"),
        ('11', 'large', 'Image size must not exceed 2 MB'),
        ('12', 'wide', 'Image dimensions must not exceed'),
    ):
        check(step + ' photo ' + name, p, lambda: invalid(name, warning), 45)


def avatar():
    p = account(register=False)
    p.generate()
    (p.home / 'root/pics/bad.png').write_bytes(b'not an image')

    def choose():
        p.click(text='Choose', type='Button')
        p.file('/home/root/pics/bad.png')
        expect(p.has("Couldn't read the image dimensions") and not p.wait(id='avatarImage')[0]['source'],
               'invalid avatar assigned or no notice')
        return 'invalid avatar rejected'

    check('13 reject bad avatar', p, choose)


def provider():
    p = account()
    p.new_item()
    p.reveal(id='ciPreview', nth=0)
    # Point the existing visible preview at the registered listing provider.
    # Disable only Qt Quick's outer cache, keeping the application cache intact.
    directory = p.cfg / 'datastore/listings/fixture'
    directory.mkdir(parents=True)
    path = directory / 'late.png'
    url = 'image://listing?id=fixture&image_id=late.png'

    def load():
        p.ev('(function(){cache = false; source = ""; source = ' + json.dumps(url) + '})()', id='ciPreview')
        return until(lambda: next((f for f in p.find(id='ciPreview')
                                  if f.get('source') == url and f.get('status') in (1, 3)), None),
                     15, 'no image provider result', .2)

    def retry():
        need(load()['status'] == 3, 'initial image was not missing')
        p.shot('14-missing')
        path.write_bytes((p.home / 'root/pics/p.png').read_bytes())
        result = load()
        expect(result['status'] == 1 and result['sw'] == 200 and result['sh'] == 150,
               f"same URL after file arrived: {result['status']}")
        return 'same URL decoded in the same window'

    def over_budget():
        sp.run(['convert', '-size', '2300x1800', 'xc:teal', 'PNG32:' + str(path)], check=True, timeout=12)
        p.shot('15-before-decoding')
        result = load()
        expect(result['status'] == 1 and result['sw'] == 2300 and result['sh'] == 1800,
               'uncacheable image did not display')
        return [result['sw'], result['sh']]

    if MODE == 'late-image':
        check('14 retry missing listing photo', p, retry, 40, risky=True)
    else:
        check('15 display image above cache budget', p, over_budget, 45, risky=True)


def fallback():
    p = account()
    p.sell('Legacy sample', '0.5')
    p.open_product('Legacy')
    full = until(lambda: next((f for f in p.find(id='productImage')
                              if f.get('status') == 1 and not f['source'].endswith('thumbnail.jpg')), None),
                 15, 'no full-size control image')

    def remove_metadata():
        p.shot('16-full-size')
        # Older records may lack the optional image list. Leave the thumbnail on disk.
        record = json.loads(p.ev('JSON.stringify(productPage.model)', id='productNameText'))
        need(record.pop('product_images', None) and record.get('key'), 'missing initial metadata')
        wanted = 'image://listing?id=' + record['key'] + '&image_id=thumbnail.jpg'
        need(wanted != full['source'], 'control is already a thumbnail')
        seen = {}

        def inspect(page, target='productImage'):
            time.sleep(1)
            image = p.wait(id=target)[0]
            if image['status'] == 1: p.reveal(id=target)
            seen[page] = [image['source'], image['status']]
            p.shot('16-' + page)

        # Rebind data only. Each Image still gets its source from the production QML.
        p.ev('productPage.model = ' + json.dumps(record), id='productNameText')
        inspect('product')
        model = json.dumps([record])
        p.click(id='sellerNameText')
        p.wait(id='profilePage')
        p.ev('profilePage.listingsModel = ' + model, id='profilePage')
        inspect('profile')
        p.click(id='neroshopLogoImageButton')
        p.wait(id='homePage')
        p.ev('itemsRepeater.model = ' + model, id='homePage')
        inspect('home', 'ciRecent')
        p.search('Legacy', 1)
        # The component roots have private ids. Use the visible CatalogPage stack.
        for index, view in enumerate(('Grid', 'List')):
            p.click(text=view + ' view', type='Button')
            need(p.ev('currentIndex', id='catalogStack') == index, 'wrong catalog view: ' + view)
            rows = model if index == 0 else json.dumps([dict(record, product_images=[])])
            p.ev('currentItem.model = ' + rows, id='catalogStack')
            inspect(view.lower())
        p.click(id='shopButton')
        p.click(text='Inventory', type='Button')
        p.wait(id='ciInventoryList')
        p.ev('listView.model = ' + model, id='ciInventoryList')
        inspect('inventory')
        expect(all(info == [wanted, 1] for info in seen.values()), seen)
        return seen

    check('16 thumbnail without image metadata', p, remove_metadata, risky=True)


def vanished():
    avatar = MODE == 'lost-avatar'
    p = account(register=not avatar)
    if avatar:
        p.generate()
        p.click(text='Choose', type='Button')
        p.file('/home/root/pics/p.png')
    else:
        p.new_item()
        p.fill('Vanishing sample', '0.5')
    image = 'avatarImage' if avatar else 'ciPreview'
    need(p.reveal(id=image)['status'] == 1, 'no initial preview')

    def submit():
        p.shot(MODE + '-preview')
        (p.home / 'root/pics/p.png').unlink()
        p.click(id='registerButton' if avatar else 'listProductButton')
        expect(p.has("Couldn't read the image file") and p.find(id=image),
               'image disappeared between preview and submit without a warning')
        need(not p.records('user' if avatar else 'listing'), 'unexpected publication')
        return 'stayed in the form'

    check('18 recheck avatar on registration' if avatar else '19 recheck photo on publish',
          p, submit, 95, risky=True)


def reputation():
    seller, buyer = profile()
    buyer.click(text='Rate', type='Button')
    buyer.click(id='ciPositive')
    buyer.type('Good service', id='commentTextArea')
    buyer.click(id='ciSubmitRating')
    need(not buyer.find(id='commentTextArea'), 'rating dialog still open')
    seller.click(id='neroshopLogoImageButton')
    until(lambda: seller.ev('Backend.getSellerRatings(User.getId()).length === 1', id='searchField'),
          100, 'rating did not reach seller', 2)

    def overview():
        buyer.shot('17-rated')
        seller.click(id='shopButton')
        value = seller.reveal(id='ciReputation')['text']
        expect(value == '100%', f'one positive rating displayed as {value}')
        return value

    check('17 store reputation from buyer rating', seller, overview)


RUNS = {'themes': themes, 'info': info, 'message': message, 'wallet': wallet,
        'photos': photos, 'avatar': avatar, 'late-image': provider, 'cache-budget': provider,
        'fallback': fallback, 'reputation': reputation,
        'lost-avatar': vanished, 'lost-photo': vanished}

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
