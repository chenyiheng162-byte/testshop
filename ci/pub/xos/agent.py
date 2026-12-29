"""python agent.py APP_DIR WORK_DIR PB_DIR GDB BIND_IP   (throw-away Windows runner).

The Windows person of a payment round that is driven from the Linux side: starts, watches and ends neroshopd.exe and
neroshop.exe, passes requests on to the driver plugin and relays connections. One JSON request per line on port 7002."""
import base64, json, os, pathlib, re, shutil, socket, subprocess as sp, sys, threading, time, traceback
APP, WORK, PB, GDB, BIND = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve(), sys.argv[4], sys.argv[5]
CFG = pathlib.Path(os.environ['LOCALAPPDATA']) / 'neroshop'
DOCS = pathlib.Path(os.environ['USERPROFILE']) / 'Documents' / 'neroshop'
STATE, FILES = WORK / 'state', WORK / 'files'
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
DETACHED = sp.CREATE_NEW_PROCESS_GROUP | sp.CREATE_NO_WINDOW
P = {'daemon': None, 'app': None, 'ipc': None, 'sock': None, 'stream': None, 'offset': 0}
NOTES = []
for d in (STATE / 'services', FILES): d.mkdir(parents=True, exist_ok=True)

def pump(a, b):
    try:
        while d := a.recv(65536): b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def join(a, b): threading.Thread(target=pump, args=(a, b), daemon=True).start(); pump(b, a); a.close(); b.close()
def serve(addr, handle):
    s = socket.socket(); s.bind(addr); s.listen(64)
    def loop():
        while True:
            c, _ = s.accept(); threading.Thread(target=handle, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
def incoming(c):  # from the Linux side: "name16-port\n" names a hidden service of this machine
    try:
        line = b''
        while not line.endswith(b'\n') and len(line) < 80:
            x = c.recv(1)
            if not x: raise OSError('closed')
            line += x
        name = line.strip().decode()
        if not re.fullmatch(r'[a-z2-7]{16}-\d+', name): raise OSError('bad name')
        s = socket.create_connection(('127.0.0.1', int((STATE / 'services' / name).read_text())), 10); s.settimeout(None)
        c.sendall(b'ok\n'); join(c, s)
    except (OSError, ValueError): c.close()

def alive(name): return P[name] is not None and P[name].poll() is None
def tasks():
    text = sp.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace').stdout
    return [(m[1], int(m[2])) for m in re.finditer(r'^"(neroshop\.exe|neroshopd\.exe|tor\.exe)","(\d+)"', text, re.M)]
def kill(pid): sp.run(['taskkill', '/f', '/pid', str(pid)], capture_output=True)

def stacks(pid, label):
    with (WORK / f'stacks-{label}-{pid}.txt').open('wb') as out:
        try: sp.run([GDB, '-p', str(pid), '-batch', '-ex', 'set pagination off', '-ex', 'set print frame-arguments none',
                     '-ex', 'thread apply all bt 40', '-ex', 'detach'], stdin=sp.DEVNULL, stdout=out, stderr=out, timeout=150)
        except sp.TimeoutExpired: pass

def do_setup(q):
    for name, pid in tasks(): kill(pid)
    for folder in (CFG, DOCS): shutil.rmtree(folder, ignore_errors=True)
    onion = q['seed_onion'].encode(); assert len(onion) == len(PUBLIC_ONION)
    for name in ('neroshop.exe', 'neroshopd.exe'):
        data = (APP / name).read_bytes()
        assert data.count(PUBLIC_ONION) or name == 'neroshop.exe'
        (APP / name).write_bytes(data.replace(PUBLIC_ONION, onion))
    (CFG / 'tor').mkdir(parents=True)
    (CFG / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
    (CFG / 'settings.json').write_text(q['settings'])
    for folder, host in zip(('hidden_service', 'hidden_service_1'), q['hosts']):
        (CFG / 'tor' / folder).mkdir()
        (CFG / 'tor' / folder / 'hostname').write_text(host + '\n')
    (STATE / 'peer').write_text(q['peer'])
    return {'ok': True}

def do_daemon(q):
    out = (WORK / 'daemon.out').open('ab')
    P['offset'] = (CFG / 'neroshop.log').stat().st_size if (CFG / 'neroshop.log').exists() else 0
    P['out_offset'] = out.tell()
    P['daemon'] = sp.Popen([str(APP / 'neroshopd.exe')], cwd=APP, stdin=sp.DEVNULL, stdout=out, stderr=out, creationflags=DETACHED,
                           env={**os.environ, 'XOS_STATE': str(STATE), 'XOS_PYTHON': sys.executable})
    return {'ok': True}

def do_status(q):
    net = sp.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, text=True, errors='replace').stdout
    ports = sorted({int(m[1]) for m in re.finditer(r':(\d+)\s+\S+\s+LISTENING', net)})
    return {'daemon': alive('daemon'), 'app': alive('app'), 'code': P['app'].poll() if P['app'] else None,
            'listens': [p for p in ports if p in (9052, 50880, 50881, 50882)], 'tasks': tasks()}

def do_log(q):
    text = b''
    for path, key in ((CFG / 'neroshop.log', 'offset'), (WORK / 'daemon.out', 'out_offset')):
        if path.exists():
            with path.open('rb') as f:
                size = path.stat().st_size
                f.seek(P.get(key, 0) if P.get(key, 0) <= size else 0); text += f.read()
    return {'text': text[-2000000:].decode(errors='replace')}

def do_open(q):
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    env = {**os.environ, 'CLICK_PORT': str(port), 'QT_QUICK_BACKEND': 'software', 'XOS_STATE': str(STATE), 'XOS_PYTHON': sys.executable}
    with (WORK / 'gui.log').open('ab') as out:
        P['app'] = sp.Popen([str(APP / 'neroshop.exe'), '-plugin', 'driver', '-platform', 'windows:dialogs=none'],
                            cwd=APP, env=env, stdin=sp.DEVNULL, stdout=out, stderr=out)
    end = time.time() + 90
    while True:
        assert alive('app'), f"neroshop exited with {P['app'].returncode}"
        try:
            P['sock'] = socket.create_connection(('127.0.0.1', port), 2); break
        except OSError:
            assert time.time() < end, 'window did not open'; time.sleep(.5)
    P['sock'].settimeout(240); P['stream'] = P['sock'].makefile('rb')
    return {'ok': True}

def do_ask(q):
    r = q['q']
    if r.get('op') == 'grab':
        path = WORK / 'grab.png'; path.unlink(missing_ok=True); r = {'op': 'grab', 'path': str(path)}
    P['sock'].sendall((json.dumps(r) + '\n').encode())
    line = P['stream'].readline()
    assert line.endswith(b'\n'), f"neroshop closed ({P['app'].poll()})"
    answer = json.loads(line)
    if r['op'] == 'grab' and answer.get('ok'): answer['png'] = base64.b64encode(path.read_bytes()).decode()
    return {'answer': answer}

def do_close(q):
    """the window is closed from outside, as a user does; if the process stays, its stacks are kept"""
    app = P['app']; note = None
    if P['sock']: P['stream'].close(); P['sock'].close(); P['sock'] = None
    if app and app.poll() is None:
        began = time.time()
        sp.run(['taskkill', '/pid', str(app.pid)], capture_output=True)  # WM_CLOSE to its windows
        try: app.wait(40); note = {'exit': hex(app.returncode & 0xffffffff), 'seconds': round(time.time() - began, 1)}
        except sp.TimeoutExpired:
            stacks(app.pid, 'close'); note = {'exit': None, 'seconds': round(time.time() - began, 1)}
            kill(app.pid); app.wait(30)
    elif app: note = {'exit': hex(app.returncode & 0xffffffff), 'seconds': 0, 'before_close': True}
    P['app'] = None
    if note: NOTES.append(note)
    return {'note': note}

def do_kill(q):
    """a crash or forced close of this person: only the program's own two processes are ended"""
    if P['sock']: P['sock'].close(); P['sock'] = None
    for name in ('app', 'daemon'):
        if alive(name): kill(P[name].pid); P[name].wait(30)
        P[name] = None
    if P['ipc']: P['ipc'].kill(); P['ipc'].wait(30); P['ipc'] = None
    return {'ok': True}

def do_hold(q):
    """a local IPC connection; neroshopd lives as long as somebody is connected"""
    P['ipc'] = sp.Popen([sys.executable, str(pathlib.Path(__file__).parent.parent / 'ipc.py'), str(PB)], stdin=sp.PIPE, stdout=sp.PIPE, text=True)
    P['ipc'].stdin.write('{"do": "hold"}\n'); P['ipc'].stdin.flush()
    return json.loads(P['ipc'].stdout.readline())

def do_put(q):
    path = FILES / pathlib.Path(q['name']).name; path.write_bytes(base64.b64decode(q['data']))
    return {'path': str(path).replace('\\', '/')}

def do_collect(q):
    out = {'closes.json': json.dumps(NOTES)}
    for path in [CFG / 'neroshop.log', WORK / 'gui.log', WORK / 'daemon.out', *WORK.glob('stacks-*.txt')]:
        if path.exists(): out[path.name] = path.read_bytes()[-1500000:].decode(errors='replace')
    return {'files': out}

def session(c):
    for line in c.makefile('rb'):
        q = json.loads(line)
        try: r = globals()['do_' + q['cmd']](q)
        except BaseException:
            r = {'failed': traceback.format_exc()[-1500:]}
        c.sendall((json.dumps(r) + '\n').encode())
        if q['cmd'] == 'quit': os._exit(0)
def do_quit(q):
    for name, pid in tasks(): kill(pid)
    return {'ok': True}

def node(c):  # the program only knows 127.0.0.1; the chain is on the Linux side
    try:
        ip = (STATE / 'peer').read_text().split(':')[0]
        s = socket.create_connection((ip, 18081), 10); s.settimeout(None); join(c, s)
    except OSError: c.close()
serve(('127.0.0.1', 18081), node)
serve((BIND, 7001), incoming)
serve((BIND, 7002), session)
print('agent ready', flush=True)
while True: time.sleep(3600)
