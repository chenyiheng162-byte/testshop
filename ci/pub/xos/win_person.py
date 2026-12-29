# Executed inside flows.py (same globals): the person who sits at the Windows machine.
XOS = json.loads(pathlib.Path('/etc/xos.json').read_text())  # {"who": .., "win": ip of Windows, "me": ip of this guest}
def rand_onion(): return base64.b32encode(os.urandom(35)).decode().lower() + '.onion'

class Agent:
    def __init__(s): s.sock = None
    def __call__(s, cmd, **q):
        if s.sock is None:
            s.sock = socket.create_connection((XOS['win'], 7002), 30); s.sock.settimeout(400); s.stream = s.sock.makefile('rb')
        s.sock.sendall((json.dumps({'cmd': cmd, **q}) + '\n').encode())
        line = s.stream.readline(); need(line, 'agent gone')
        r = json.loads(line); need('failed' not in r, f'agent {cmd}: {r.get("failed")}')
        return r
agent = Agent()

def bridge(hosts):
    """Linux side of the stand-in transport: the Windows services appear as socket files like all the others,
    and Windows reaches the Linux ones through port 7000. Port 18081 leads to chain node A."""
    def pump(a, b):
        try:
            while d := a.recv(65536): b.sendall(d)
        except OSError: pass
        for x in (a, b):
            try: x.shutdown(socket.SHUT_RDWR)
            except OSError: pass
    def join(a, b): threading.Thread(target=pump, args=(a, b), daemon=True).start(); pump(b, a); a.close(); b.close()
    def serve(sock, handle):
        def loop():
            while True:
                c, _ = sock.accept(); threading.Thread(target=handle, args=(c,), daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()
    def outward(name):
        def handle(c):
            try:
                u = socket.create_connection((XOS['win'], 7001), 10); u.sendall(name.encode() + b'\n')
                need(u.recv(3) == b'ok\n', 'no service'); u.settimeout(None); join(c, u)
            except (OSError, RuntimeError): c.close()
        return handle
    for host, port in zip(hosts, (50881, 50882)):
        name = f'{host[:16]}-{port}'; path = LOOP / name; path.unlink(missing_ok=True)
        s = socket.socket(socket.AF_UNIX); s.bind(str(path)); s.listen(64); serve(s, outward(name))
    def inward(c):
        try:
            line = b''
            while not line.endswith(b'\n') and len(line) < 80:
                x = c.recv(1); need(x, 'closed'); line += x
            name = line.strip().decode(); need(re.fullmatch(r'[a-z2-7]{16}-\d+', name), 'bad name')
            u = socket.socket(socket.AF_UNIX); u.connect(str(LOOP / name)); c.sendall(b'ok\n'); join(c, u)
        except (OSError, RuntimeError): c.close()
    def chain(c):
        try:
            u = socket.create_connection((NODEIP, 18081), 10); u.settimeout(None); join(c, u)
        except OSError: c.close()
    for port, handle in ((7000, inward), (18081, chain)):
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((XOS['me'], port)); s.listen(64); serve(s, handle)

class Proc:
    """what flows.py asks of p.app"""
    def poll(s):
        r = agent('status'); return None if r['app'] else (r['code'] or 0)

class WinP(P):
    def __init__(s, name, screen=None, size=None):
        s.name, s.screen, s.words, s.app, s.ipc, s.daemon = name, 'windows', None, None, None, None
        s.home = ROOT / name; s.cfg = s.home / 'cfg'; s.cfg.mkdir(parents=True)
        s.log = OUT / f'{name}-daemon.log'; s.variant = None
    def netup(s, i): s.i = i
    def ns(s, *c): return ['echo', 'windows']
    def text(s):
        t = re.sub(r'\x1b\[[0-9;]*m', '', agent('log')['text'])
        s.log.write_text(re.sub(r'[A-Za-z0-9~+/=-]{300,}', '<long>', t)); return t
    def start_daemon(s):
        began = time.time()
        if not getattr(s, 'ready', False):
            hosts = [rand_onion(), rand_onion()]; bridge(hosts)
            agent('setup', seed_onion=seed_onion[0], settings=(s.cfg / 'settings.json').read_text(), hosts=hosts, peer=f"{XOS['me']}:7000")
            s.ready = True
        agent('daemon'); s.daemon = True
        def up():
            r = agent('status'); need(r['daemon'], f'{s.name}: neroshopd exited: {s.text()[-800:]}')
            return '.onion' in s.text() and 50881 in r['listens'] and 50880 in r['listens']
        until(up, 180, f'{s.name}: neroshopd does not start', 2)
        until(lambda: f'RECEIVED from {seed_onion[0]}' in s.text(), 300, f'{s.name}: the seed does not answer: {s.text()[-800:]}', 3)
        R.setdefault('join_seconds', []).append([s.name, round(time.time() - began, 1)])
    def holder(s): need('error' not in agent('hold'), 'no IPC'); s.ipc = True
    def open(s): agent('open'); s.app = Proc(); s.wait(id='newUserButton')
    def close_window(s):
        if s.app: fact(f'{s.name}.close.{shots[0]}.{ms()}', agent('close')['note']); s.app = None
    def ask(s, op, **q): return agent('ask', q={'op': op, **q})['answer']
    def grab(s, path):
        r = s.ask('grab'); need(r.get('ok'), f'no screenshot: {r}'); pathlib.Path(path).write_bytes(base64.b64decode(r['png']))
    def picture(s, name, data): return agent('put', name=name, data=base64.b64encode(data).decode())['path']
    def connect(s, node):
        s.ev(f'Wallet.nodeConnect("127.0.0.1", "18081")')
    def kill(s):
        agent('kill'); s.app = s.daemon = s.ipc = None

def collect_windows():
    for name, text in agent('collect')['files'].items():
        for p in people:
            if p.words: text = text.replace(p.words, '[seed]')
        (OUT / f'win-{name}').write_text(text)
    agent('quit')
