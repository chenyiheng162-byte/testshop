"""Stands in for tor\\tor.exe on the Windows side; same idea as ../faketor. A connection to an .onion address goes to
the local port of a hidden service of this machine, or through the bridge to the Linux side. Everything else is refused.
SIMULATED: no anonymity, no Tor delays, no lost circuits."""
import base64, ctypes, os, pathlib, re, socket, sys, threading, time
conf = sys.argv[sys.argv.index('-f') + 1]
rc = sys.stdin.read() if conf == '-' else pathlib.Path(conf).read_text()
STATE = pathlib.Path(os.environ['XOS_STATE'])  # services/<name16>-<port> holds the local port, peer holds ip:port
socks = int(re.search(r'^SocksPort \S*?:?(\d+)$', rc, re.M)[1])
def pump(a, b):
    try:
        while d := a.recv(4096): b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def join(a, b): threading.Thread(target=pump, args=(a, b), daemon=True).start(); pump(b, a); a.close(); b.close()
def read(c, n):
    d = b''
    while len(d) < n:
        x = c.recv(n - len(d))
        if not x: raise OSError('closed')
        d += x
    return d
def reach(name):
    local = STATE / 'services' / name
    if local.exists(): return socket.create_connection(('127.0.0.1', int(local.read_text())), 10)
    ip, port = (STATE / 'peer').read_text().split(':')
    u = socket.create_connection((ip, int(port)), 10); u.sendall(name.encode() + b'\n')
    if read(u, 3) != b'ok\n': raise OSError('no such service')
    u.settimeout(None); return u
def proxy(c):
    try:
        read(c, read(c, 2)[1]); c.sendall(b'\5\0')
        kind = read(c, 4)[3]
        host = read(c, read(c, 1)[0]).decode() if kind == 3 else (read(c, 4 if kind == 1 else 16), '')[1]
        port = int.from_bytes(read(c, 2), 'big')
        try:
            if not host.endswith('.onion'): raise OSError('refused')
            u = reach(f'{host[:16]}-{port}'); u.settimeout(None)
        except OSError: c.sendall(b'\5\4\0\1' + bytes(6)); c.close(); return
        c.sendall(b'\5\0\0\1' + bytes(6)); join(c, u)
    except OSError: c.close()
(STATE / 'services').mkdir(parents=True, exist_ok=True)
for d, v, p in re.findall(r'^HiddenServiceDir (.+)\nHiddenServicePort (\d+) 127\.0\.0\.1:(\d+)', rc, re.M):
    d = pathlib.Path(d.strip().strip('"')); d.mkdir(parents=True, exist_ok=True); f = d / 'hostname'
    if not f.exists(): f.write_text(base64.b32encode(os.urandom(35)).decode().lower() + '.onion\n')
    (STATE / 'services' / f'{f.read_text()[:16]}-{v}').write_text(p)
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1); s.bind(('127.0.0.1', socks)); s.listen(64)
if '__OwningControllerProcess' in sys.argv:  # as tor does it: exit once the owner is gone
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    owner = k.OpenProcess(0x100000, False, int(sys.argv[sys.argv.index('__OwningControllerProcess') + 1]))
    def watch():
        while k.WaitForSingleObject(ctypes.c_void_p(owner), 0) == 258: time.sleep(15)
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()
LINE = 'Stand-in for Tor: Bootstrapped 100% (done): Done'
try: print(LINE, flush=True)
except OSError: pass
log = re.search(r'^Log notice file (.+)$', rc, re.M)
def note():
    while True:  # the GUI only looks at the log when it grows
        with open(log[1].strip().strip('"'), 'a') as f: f.write(LINE + '\n')
        time.sleep(3)
if log: threading.Thread(target=note, daemon=True).start()
while True:
    c, _ = s.accept(); threading.Thread(target=proxy, args=(c,), daemon=True).start()
