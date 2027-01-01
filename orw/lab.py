"""Linux users + Xvfb + port offsets. Run by flows.py on disposable Linux hosts only."""
import ctypes, datetime, json, os, pathlib, pty, random, re, secrets, shutil, signal
import socket, struct, subprocess as sp, sys, tempfile, threading, time, zlib
import urllib.request

MODE, SOURCE, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
os.environ.clear()
os.umask(0o022)
os.environ.update(PATH=os.defpath + ':/usr/sbin:/sbin', LANG='C.UTF-8', HOME='/root')
OUT.mkdir(parents=True, mode=0o700)
(OUT / 'shots').mkdir()
ROOT = pathlib.Path(tempfile.mkdtemp(prefix='orw-', dir='/tmp'))
ROOT.chmod(0o755)
LOOP = ROOT / 'loop'
LOOP.mkdir()
LOOP.chmod(0o1777)
APP = ROOT / 'app'
APP.mkdir()
private = ROOT / 'private'
private.mkdir(mode=0o700)
PORTMAP = str(APP / 'portmap.so')
SEED = 'a'*56 + '.onion'
NODEIP = '127.0.0.1'
R = dict(mode=MODE, status='running', steps=[], results={}, facts={})
running, users, people = [], [], []
tag = 'ow' + secrets.token_hex(4)
# Every scenario gets its own ports, the previous one may leave some in TIME_WAIT.
SHIFT = 100 * ['A', 'B', 'C-refund', 'C-dispute', 'D', 'S', 'S-offline', 'S-escrow', 'M', 'E'].index(MODE)
# Distinct X and chain endpoints even after a forced stop. The GUI still sees
# its configured local node at 18081 via portmap.so.
OFFSET = 4 * (SHIFT // 100)
R['endpoints'] = dict(rpc=[18081 + OFFSET, 28081 + OFFSET], wallet=18090 + OFFSET,
                      displays=[i + OFFSET for i in range(111, 115)], app_shift=SHIFT)
shots = [0]

def now(): return datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S.%f')[:10]
def say(*a): print(now(), *a, flush=True)
def save():
    (OUT / 'result.tmp').write_text(json.dumps(R, indent=1))
    (OUT / 'result.tmp').replace(OUT / 'result.json')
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
        except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait(timeout=5)

def photo(hue, seed):
    rnd = random.Random(seed); w, h = 320, 240
    raw = b''.join(b'\0' + bytes(min(255, c + rnd.randrange(32)) for _ in range(w) for c in hue) for _ in range(h))
    def chunk(t, d): return struct.pack('!I', len(d)) + t + d + struct.pack('!I', zlib.crc32(t + d))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')


def prepare():
    # Adopt and reap orphaned Tor stand-ins even when PID 1 is a notebook.
    if ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) != 0:
        say('subreaper unavailable, relying on PID 1')
    for name in ('neroshop', 'neroshopd', 'tor', 'driver.so', 'portmap.so', 'monerod', 'monero-wallet-rpc'):
        dst = APP / name
        shutil.copyfile(SOURCE / name, dst)
        dst.chmod(0o755)
    daemon = (APP / 'neroshopd').read_bytes()
    need(SEED.encode() in daemon and
         b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion' not in daemon,
         'unexpected daemon bootstrap')
    for screen in R['endpoints']['displays']:
        need(not pathlib.Path(f'/tmp/.X11-unix/X{screen}').exists(), f'display {screen} in use')
    for port in [base + OFFSET for base in (18081, 18180, 28081, 28180, 18090)] + [
            p + off + SHIFT for p in (9052, 50880, 50881, 50882) for off in range(1000, 6000, 1000)]:
        with socket.socket() as s:
            need(s.connect_ex((NODEIP, port)) != 0, f'port already in use: {port}')

def cleanup():
    failures = []
    for proc in reversed(running):
        try: os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError: pass
    time.sleep(2)
    for proc in reversed(running):
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        try: proc.wait(timeout=5)
        except sp.TimeoutExpired: failures.append(str(proc.pid))
    for _ in range(30):
        try:
            if os.waitpid(-1, os.WNOHANG)[0] == 0:
                time.sleep(0.1)
        except ChildProcessError:
            break
    for user in reversed(users):
        try:
            if sp.run(['userdel', '-r', user], timeout=5).returncode:
                failures.append(user)
        except sp.TimeoutExpired:
            failures.append(user)
    shutil.rmtree(ROOT)
    need(not failures, 'could not remove ' + str(failures))

class Person:
    def __init__(s, name, screen=None, settings=None):
        if screen: screen = ':' + str(int(screen[1:]) + OFFSET)
        s.name, s.screen = name, screen
        s.app = s.daemon = s.sock = s.words = s.ipc = s.offline = None
        s.log = OUT / f'{name}-daemon.log'
        s.log.touch()
        s.user = tag + name
        s.home = pathlib.Path('/home') / s.user
        need(not s.home.exists(), 'user directory exists')
        sp.run(['useradd', '-U', '-m', '-d', str(s.home), s.user], check=True, timeout=180)
        users.append(s.user)
        s.off = 1000 * len(users) + SHIFT
        (s.home / 'off').write_text(str(s.off))
        (s.home / 'loop').symlink_to(LOOP)
        (s.home / 'tor').symlink_to(APP / 'tor')
        s.cfg = s.home / '.config/neroshop'
        s.cfg.mkdir(parents=True)
        (s.home / 'run').mkdir(mode=0o700)
        (s.home / 'pics').mkdir()
        if screen:
            people.append(s)
            start(['Xvfb', screen, '-screen', '0', '1200x1080x24', '-ac', '-nolisten', 'tcp'], 'x.log')
            time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text(json.dumps(settings))
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
        else:
            hs = s.cfg / 'tor/hidden_service'
            hs.mkdir(parents=True, mode=0o700)
            (hs / 'hostname').write_text(SEED + '\n')
        sp.run(['chown', '-hR', s.user + ':' + s.user, s.home], check=True, timeout=30)

    def cmd(s, *args):
        return ['setpriv', '--reuid', s.user, '--regid', s.user, '--clear-groups',
                'sh', '-c', 'cd "$HOME" && exec "$@"', 'sh', *args]
    def env(s):
        return {'HOME': str(s.home), 'USER': s.user, 'XDG_RUNTIME_DIR': str(s.home / 'run'),
                'PORT_OFF': str(s.off), 'CHAIN_OFF': str(OFFSET), 'LD_PRELOAD': PORTMAP, 'NONET_SO': PORTMAP}
    def listens(s, port):
        return f':{port+s.off} ' in sp.run(['ss', '-Hltn'], capture_output=True, text=True, check=True, timeout=5).stdout

    def text(s):
        with open(s.log, 'rb') as f: f.seek(s.mark); return re.sub(r'\x1b\[[0-9;]*m', '', f.read().decode(errors='replace'))

    def start_daemon(s):
        s.mark = s.log.stat().st_size; m, f = pty.openpty(); program = APP / 'neroshopd'; began = time.time()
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
        if s.screen: until(lambda: f'RECEIVED from {SEED}' in s.text(), 300, f'{s.name}: the seed does not answer', 2) # the first one gets no peers yet
        need('Stand-in for Tor' in s.text() and s.listens(9052), 'missing local stand-in')
        if not s.screen:
            need(f'Address: {SEED}' in s.text() and not s.listens(50880), 'wrong seed')
        R.setdefault('join_seconds', []).append([s.name, round(time.time() - began, 1)])

    def open(s):
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True); program = APP / 'neroshop'
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so:{PORTMAP}', f'CLICK_SOCKET={path}', program), f'{s.name}-gui.log',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
        def join():
            need(s.app.poll() is None, f'{s.name}: neroshop exited with {s.app.returncode}')
            try: s.sock = socket.socket(socket.AF_UNIX); s.sock.settimeout(240); s.sock.connect(str(path)); return True
            except OSError: return None
        until(join, 90, f'{s.name}: window did not open'); s.buf = b''
        s.wait(id='newUserButton')
        need(s.listens(9052) and s.listens(50880), 'missing local SOCKS or IPC')
    def close_window(s):
        if s.app:
            s.sock.close()
            stop(s.app)
            s.app = s.sock = None

    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 1))
    def wait(s, sec=60, enabled=False, **q): return until(lambda: [f for f in s.find(**q) if f['enabled'] or not enabled], sec, f'{s.name}: {q} not on the screen', 0.3)

    def reveal(s, full=False, **q):
        nth = q.get('nth', 0)
        for _ in range(8):
            f = s.wait(**q)[nth]
            if f['whole'] and f['shown'] and (not full or f['fullyVisible']): return f
            s.ask('eval', expr='(function(){var a=[],p=parent; while(p){ if(p.contentY!==undefined && p.contentHeight>p.height) a.unshift(p); p=p.parent} for(var i=0;i<a.length;i++){var q=a[i]; var d=mapToItem(q,0,height/2).y-q.height/2; q.contentY=Math.max(q.originY||0,Math.min(q.contentY+d,(q.originY||0)+q.contentHeight-q.height))} return a.length})()', **{**q, 'nth': nth}); time.sleep(0.6)
        raise RuntimeError(f'cannot scroll to {q}: {s.wait(**q)[nth]}')

    def click(s, sec=60, **q):
        s.wait(sec, enabled=True, **q); s.reveal(**q); r = s.ask('click', **q)
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.4)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok') and r['length'] == len(value), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def grab(s, path): sp.run(['import', '-display', s.screen, '-window', 'root', str(path)], check=True, timeout=8)
    def shot(s, what):
        if s.offline:
            need(s.app is None and s.daemon.poll() is not None and s.ports_closed(),
                 f'{s.name}: expected both processes offline')
            shots[0] += 1
            name = f'{MODE}-{shots[0]:02}-{s.name}-{what}-offline.png'
            s.grab(OUT / 'shots' / name)
            R['steps'].append(dict(who=s.name, what=what, shot=name, offline_pids=s.offline))
            return OUT / 'shots' / name
        if s.find(id='backupText') or s.find(id='seedInput') or any(re.match(r'\d+\.   [a-z]+$', t) for t in s.texts()):
            say('skipping sensitive screen', what)
            return
        shots[0] += 1; name = f'{MODE}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.7); s.grab(OUT / 'shots' / name)
        say(f'{s.name}: {what}'); R['steps'].append({'who': s.name, 'what': what, 'shot': name})
        return OUT / 'shots' / name
    def register(s):
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
        s.click(id='registerButton'); s.wait(120, id='walletButton'); time.sleep(3)
        s.address = s.ev('Wallet.getPrimaryAddress()')
        need(re.fullmatch(r'4[A-Za-z0-9]{94}', s.address), 'bad wallet address')
    def login(s):
        s.click(id='restoreFromSeedButton'); s.type(s.words, id='seedInput'); s.type('1', id='walletRestoreHeightField')
        s.click(id='loginButton'); s.wait(180, id='searchField'); time.sleep(3)
    # --- listings
    def sell(s, name, pictures, price='0.5', stock=1, methods=()):
        ext = ['png' if d[:4] == b'\x89PNG' else 'jpg' for d in pictures]
        paths = [s.picture(f'p{i}.{ext[i]}', data) for i, data in enumerate(pictures)]
        s.click(id='shopButton'); s.click(text='Inventory', type='Button'); s.click(id='addProductButton'); s.wait(id='productNameField')
        s.type(name, id='productNameField'); s.click(id='currencyBox'); time.sleep(0.6); s.click(text='XMR')
        s.type(price, id='productPriceField')
        if stock != 1: s.type(str(stock), id='productQuantityField')
        s.type('For testing: ' + name, id='productDescriptionEdit')
        for i in range(len(pictures)):
            f = s.reveal(id='chooseFileButton') # the row; the later slots are to the right of the first
            for _ in range(10): # well inside the dialog, a button at its edge does not get the click
                f = s.find(id='chooseFileButton')[0]
                if f['y'] < f['window_h'] - 220: break
                s.ask('wheel', x=185, y=400, delta=-120, id='chooseFileButton'); time.sleep(0.6)
            need(s.ask('click', id='chooseFileButton', nth=i).get('ok'), f'choose file {i}'); time.sleep(1)
            r = s.ask('file', value=paths[i]); need(r.get('ok'), f'file dialog: {r}'); time.sleep(1.5)
            until(lambda: s.find(id='chooseFileButton')[i]['enabled'], 60, 'photo not prepared', 0.5)
        for t in (*(methods or (s.option,)), 'Monero', 'Shipping', 'Standard'): # the dialog unchecks all of them after each listing
            if not s.reveal(text=t, type='CheckBox').get('checked'): s.click(text=t, type='CheckBox')
        s.reveal(id='listProductButton'); s.click(id='listProductButton')
        until(lambda: not s.find(id='productNameField'), 90, 'the item window did not close: ' + str(s.texts())[:600]); time.sleep(1.5)
    def picture(s, name, data):
        path = s.home / 'pics' / name
        path.write_bytes(data)
        path.chmod(0o644)
        return str(path)

    def ev(s, expr, **q):
        r = s.ask('eval', expr=expr, **(q or {'id':'walletButton'}))
        need(r.get('ok'), f'eval {expr}: {r}')
        return r.get('value')
    def escrows(s): return json.loads(s.ev('JSON.stringify(User.getEscrows())'))
    def rows(s): return json.loads(s.ev('JSON.stringify(User.getOrders())'))
    def orders(s):
        s.click(id='ordersButton')
        s.wait(obj='refreshButton')
    def detach_window(s):
        # A separate IPC connection keeps neroshopd alive across GUI-only restarts.
        need(not s.offline and s.app.poll() is None and s.daemon.poll() is None,
             s.name + ': cannot close a dead process')
        if not s.ipc:
            s.ipc = socket.create_connection((NODEIP, 50880 + s.off), 10)
        s.close_window()

    def ports_closed(s):
        return not any(s.listens(port) for port in (50880, 50881, 50882, 9052))

    def shutdown(s):
        old = (s.app.pid, s.daemon.pid)
        s.detach_window()
        s.ipc.close()
        s.ipc = None
        s.daemon.wait(600)
        until(s.ports_closed, 45, s.name + ': ports not released')
        s.offline = old
        say(s.name, 'offline', old)

    def resume(s):
        need(s.offline and s.ports_closed(), s.name + ': not offline')
        old = s.offline
        s.start_daemon()
        s.login_orders()
        new = (s.app.pid, s.daemon.pid)
        need(all(a != b for a, b in zip(old, new)), s.name + ': processes not replaced')
        R.setdefault('restarts', []).append(dict(who=s.name, old=old, new=new))
        s.offline = None
        say(s.name, 'restarted', old, new)

    def reopen(s, daemon=False):
        if daemon:
            s.shutdown()
            s.resume()
        else:
            s.detach_window()
            s.login_orders()

    def login_orders(s):
        s.open()
        s.login()
        need(s.ask('resize', w=1100, h=1000).get('ok'), 'could not resize')
        need(s.ev('Wallet.getPrimaryAddress()') == s.address, 'wrong restored wallet')
        s.ev('Wallet.nodeConnect("127.0.0.1", "18081")')
        until(lambda: s.ev('Wallet.isSynced()'), 180, s.name + ' wallet did not sync')
        s.orders()

def rpc(port, path, body=None, timeout=60):
    r = urllib.request.urlopen(urllib.request.Request(f'http://{NODEIP}:{port+OFFSET}/{path}',
        data=json.dumps(body or {}).encode(), headers={'Content-Type': 'application/json'}), timeout=timeout)
    return json.loads(r.read())
def jrpc(port, method, params=None, timeout=600):
    r = rpc(port, 'json_rpc', {'jsonrpc': '2.0', 'id': '0', 'method': method, 'params': params or {}}, timeout)
    need('error' not in r, f'{method}: {r.get("error")}'); return r['result']

class Node:
    def __init__(s, name, port, p2p, peer): s.name, s.port, s.p2p, s.peer, s.p = name, port, p2p, peer, None
    def start(s):
        s.p = start([APP / 'monerod', '--regtest', '--fixed-difficulty', '1', '--non-interactive', '--no-igd', '--no-zmq', '--hide-my-port',
            '--data-dir', private / s.name, '--p2p-bind-ip', '127.0.0.1', '--p2p-bind-port', s.p2p + OFFSET, '--add-exclusive-node', f'127.0.0.1:{s.peer+OFFSET}', '--allow-local-ip',
            '--rpc-bind-ip', NODEIP, '--rpc-bind-port', s.port + OFFSET, '--confirm-external-bind', '--disable-dns-checkpoints', '--check-updates', 'disabled',
            '--log-file', OUT / f'monerod-{s.name}.log'], f'monerod-{s.name}.out', {'LD_PRELOAD': PORTMAP})
        def ok():
            need(s.p.poll() is None, f'monerod {s.name} exited')
            try: return jrpc(s.port, 'get_info', timeout=5)
            except OSError: return None
        info = until(ok, 120, f'monerod {s.name} does not answer', 0.2)
        need(info['nettype'] == 'fakechain', 'not a regtest node')
    def height(s): return jrpc(s.port, 'get_info')['height']
A = Node('A', 18081, 18180, 28180); B = Node('B', 28081, 28180, 18180)

def level():
    until(lambda: A.height() == B.height(), 120, 'A and B do not agree on the height', 0.3)
def mine(n, node=None):
    node = node or A
    while n > 0:
        jrpc(node.port, 'generateblocks', {'amount_of_blocks': min(n, 10), 'wallet_address': MINER}); n -= 10

# --- wallet tool for funding and for reading the result (the official monero-wallet-rpc)
def wallet_tool():
    (private / 'wr').mkdir(exist_ok=True)
    proc = start([APP / 'monero-wallet-rpc', '--wallet-dir', private / 'wr', '--daemon-address', f'{NODEIP}:{18081+OFFSET}', '--trusted-daemon', '--allow-mismatched-daemon-version',
           '--rpc-bind-ip', NODEIP, '--disable-rpc-login', '--rpc-bind-port', 18090 + OFFSET, '--log-file', OUT / 'wallet-rpc.log'], 'wallet-rpc.out', {'LD_PRELOAD': PORTMAP})
    def ok():
        need(proc.poll() is None, 'wallet RPC exited')
        try: return jrpc(18090, 'get_version', timeout=5)
        except OSError: return None
    until(ok, 60, 'wallet-rpc does not answer')
def wallet(name, seed=None, height=0):
    try: jrpc(18090, 'close_wallet')
    except Exception: pass
    if ((private / 'wr') / f'{name}.keys').exists(): jrpc(18090, 'open_wallet', {'filename': name, 'password': ''})
    else: jrpc(18090, 'restore_deterministic_wallet', {'filename': name, 'password': '', 'seed': seed, 'restore_height': height, 'language': 'English'})
    jrpc(18090, 'set_daemon', {'address': f'{NODEIP}:{18081+OFFSET}', 'trusted': True}); jrpc(18090, 'refresh', {'start_height': height})
def make_miner():
    global MINER
    jrpc(18090, 'create_wallet', {'filename': 'first', 'password': '', 'language': 'English'})
    seed = jrpc(18090, 'query_key', {'key_type': 'mnemonic'})['key']
    wallet('miner', seed); MINER = jrpc(18090, 'get_address')['address']; mine(130); level(); wallet('miner')


