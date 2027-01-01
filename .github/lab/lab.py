"""Linux users + Xvfb + port offsets. Run by flows.py in a disposable private namespace only."""
import ctypes, datetime, json, os, pathlib, pty, random, re, shutil, signal
import socket, struct, subprocess as sp, sys, tempfile, threading, time, zlib
from secrets import token_hex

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
R = dict(mode=MODE, steps=[], results={}, facts={})
running, users, people = [], [], []
tag = 'ow' + token_hex(4)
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
        except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()

def photo(hue, seed):
    rnd = random.Random(seed); w, h = 320, 240
    raw = b''.join(b'\0' + bytes(min(255, c + rnd.randrange(32)) for _ in range(w) for c in hue) for _ in range(h))
    def chunk(t, d): return struct.pack('!I', len(d)) + t + d + struct.pack('!I', zlib.crc32(t + d))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b'')


def prepare():
    # Adopt and reap orphaned Tor stand-ins even when PID 1 is a notebook.
    if ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) != 0:
        say('subreaper unavailable, relying on PID 1')
    for name in ('neroshop', 'neroshopd', 'tor', 'driver.so', 'portmap.so'):
        dst = APP / name
        shutil.copyfile((SOURCE / MODE if name.startswith('neroshop') else SOURCE) / name, dst)
        dst.chmod(0o755)
    daemon = (APP / 'neroshopd').read_bytes()
    need(SEED.encode() in daemon and
         b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion' not in daemon,
         'unexpected daemon bootstrap')
    for screen in (111, 112, 113):
        need(not pathlib.Path(f'/tmp/.X11-unix/X{screen}').exists(), f'display {screen} in use')
    for port in [18081, 18180, 28081, 28180, 18090] + [
            p + off for p in (9052, 50880, 50881, 50882) for off in range(1000, 5000, 1000)]:
        with socket.socket() as s:
            need(s.connect_ex((NODEIP, port)) != 0, f'port already in use: {port}')

def cleanup():
    for proc in reversed(running):
        try: os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError: pass
    time.sleep(2)
    for proc in reversed(running):
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        proc.wait()
    for _ in range(30):
        try:
            if os.waitpid(-1, os.WNOHANG)[0] == 0:
                time.sleep(0.1)
        except ChildProcessError:
            break
    failures = []
    for user in reversed(users):
        if sp.run(['userdel', '-r', user], timeout=5).returncode:
            failures.append(user)
    shutil.rmtree(ROOT)
    need(not failures, 'could not remove ' + str(failures))

class Person:
    def __init__(s, name, screen=None, settings=None):
        s.name, s.screen = name, screen
        s.app = s.daemon = s.sock = s.words = s.ipc = None
        s.log = OUT / f'{name}-daemon.log'
        s.log.touch()
        s.user = tag + name
        s.home = pathlib.Path('/home') / s.user
        need(not s.home.exists(), 'user directory exists')
        sp.run(['useradd', '-U', '-m', '-d', str(s.home), s.user], check=True)
        users.append(s.user)
        s.off = 1000 * len(users)
        (s.home / 'off').write_text(str(s.off))
        (s.home / 'loop').symlink_to(LOOP)
        (s.home / 'tor').symlink_to(APP / 'tor')
        s.cfg = s.home / '.config/neroshop'
        s.cfg.mkdir(parents=True)
        (s.home / 'run').mkdir(mode=0o700)
        (s.home / 'pics').mkdir()
        if screen:
            people.append(s)
            start(['Xvfb', screen, '-screen', '0', '1280x960x24', '-ac', '-nolisten', 'tcp'], 'x.log')
            time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text(json.dumps(settings))
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
        else:
            hs = s.cfg / 'tor/hidden_service'
            hs.mkdir(parents=True, mode=0o700)
            (hs / 'hostname').write_text(SEED + '\n')
        sp.run(['chown', '-hR', s.user + ':' + s.user, s.home], check=True)

    def cmd(s, *args):
        return ['setpriv', '--reuid', s.user, '--regid', s.user, '--clear-groups',
                'sh', '-c', 'cd "$HOME" && exec "$@"', 'sh', *args]
    def env(s):
        return {'HOME': str(s.home), 'USER': s.user, 'XDG_RUNTIME_DIR': str(s.home / 'run'),
                'PORT_OFF': str(s.off), 'LD_PRELOAD': PORTMAP, 'NONET_SO': PORTMAP}
    def listens(s, port):
        return f':{port+s.off} ' in sp.run(['ss', '-Hltn'], capture_output=True, text=True).stdout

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
            need(s.daemon.poll() is None, f'{s.name}: neroshopd exited')
            return '.onion' in s.text() and s.listens(50881) and (not s.screen or s.listens(50880))
        until(up, 180, f'{s.name}: neroshopd does not start')
        if s.screen: until(lambda: f'RECEIVED from {SEED}' in s.text(), 300, f'{s.name}: the seed does not answer', 2) # the first one gets no peers yet
        need('Stand-in for Tor' in s.text() and s.listens(9052), 'missing local stand-in')
        if not s.screen:
            need(f'Address: {SEED}' in s.text() and not s.listens(50880), 'wrong seed')
        R.setdefault('join_seconds', []).append([s.name, round(time.time() - began, 1)])

    def open(s):
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True); program = APP / getattr(s,'exe','neroshop')
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so:{PORTMAP}', f'CLICK_SOCKET={path}', program), f'{s.name}-gui.log',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1'})
        def join():
            need(s.app.poll() is None, f'{s.name}: neroshop exited with {s.app.returncode}')
            try: s.sock = socket.socket(socket.AF_UNIX); s.sock.settimeout(240); s.sock.connect(str(path)); return True
            except OSError: return None
        until(join, 90, f'{s.name}: window did not open'); s.buf = b''
        s.wait(id='newUserButton')
        need(s.listens(9052) and s.listens(50880), 'missing local SOCKS or IPC')
    def close_window(s):
        if s.app: s.sock.close(); stop(s.app); s.app = None

    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 1))
    def wait(s, sec=60, enabled=False, **q): return until(lambda: [f for f in s.find(**q) if f['enabled'] or not enabled], sec, f'{s.name}: {q} not on the screen', 0.3)

    def reveal(s, **q):
        nth = q.get('nth', 0)
        for _ in range(8):
            f = s.wait(**q)[nth]
            if f['whole'] and f['shown']: return f
            s.ask('eval', expr='(function(){var a=[],p=parent; while(p){ if(p.contentY!==undefined && p.contentHeight>p.height) a.unshift(p); p=p.parent} for(var i=0;i<a.length;i++){var q=a[i]; var d=mapToItem(q,0,0).y-q.height/2; q.contentY=Math.max(q.originY||0,Math.min(q.contentY+d,(q.originY||0)+q.contentHeight-q.height))} return a.length})()', **{**q, 'nth': nth}); time.sleep(0.6)
        raise RuntimeError(f'cannot scroll to {q}: {s.wait(**q)[nth]}')

    def click(s, sec=60, **q):
        s.wait(sec, enabled=True, **q); s.reveal(**q); r = s.ask('click', **q)
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.4)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok') and r['length'] == len(value), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def grab(s, path):
        sp.run(['import', '-display', s.screen, '-window', 'root', str(path)], check=True, timeout=8)
    def shot(s, what):
        if s.find(id='backupText') or s.find(id='seedInput') or any(re.match(r'\d+\.   [a-z]+$', t) for t in s.texts()):
            say('skipping sensitive screen', what)
            return
        shots[0] += 1; name = f'{MODE}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.7); s.grab(OUT / 'shots' / name)
        say(f'{s.name}: {what}'); R['steps'].append({'who': s.name, 'what': what, 'shot': name})
        return OUT / 'shots' / name
    def register(s):
        password = s.pw = token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField'); s.click(id='generateKeysButton')
        s.wait(90, id='walletPageNextButton')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField')
        s.click(id='registerButton'); s.wait(60, id='walletButton')

        need(s.ev("User.logged"), "registration")
    def login(s):
        s.wait(id='walletFileField') if s.find(id='walletFileField') else s.click(id='restoreFromFileButton')
        file = next(s.home.rglob(s.name+'.keys'))
        s.ev('walletFileField.text='+json.dumps(str(file)), id='walletFileField')
        s.type(s.pw, id='walletPasswordRestoreField')
        s.click(id='loginButton'); s.wait(65, id='searchField')
        need(s.ev('User.logged'), 'login')
    def reopen(s):
        if not s.ipc: s.ipc = socket.create_connection((NODEIP, 50880+s.off),10)
        s.close_window()
        s.open()
        s.login()
        s.size()
    def size(s):
        need(s.ask('resize', w=1280,h=900).get('ok'),'resize')
        time.sleep(1)
    def picture(s, name, data):
        path = s.home / 'pics' / name
        path.write_bytes(data)
        path.chmod(0o644)
        return str(path)

    def ev(s, expr, **q):
        r = s.ask('eval', expr=expr, **(q or {'id':'walletButton'}))
        need(r.get('ok'), f'eval {expr}: {r}')
        return r.get('value')
