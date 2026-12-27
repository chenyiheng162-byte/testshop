"""relay.py tcp:PORT|unix:PATH|HOST:PORT ... from the first to the second. Joins a network namespace to the outside."""
import os, socket, sys, threading
a, b = sys.argv[1:]
def pump(x, y):
    try:
        while d := x.recv(65536): y.sendall(d)
    except OSError: pass
    for s in (x, y):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
def handle(c):
    try:
        if b.startswith('unix:'): o = socket.socket(socket.AF_UNIX); o.connect(b[5:])
        else: h, p = b.rsplit(':', 1); o = socket.create_connection((h, int(p)), 20); o.settimeout(None)
    except OSError: c.close(); return
    threading.Thread(target=pump, args=(c, o), daemon=True).start(); pump(o, c); c.close(); o.close()
if a.startswith('unix:'):
    if os.path.exists(a[5:]): os.unlink(a[5:])
    l = socket.socket(socket.AF_UNIX); l.bind(a[5:])
else: l = socket.socket(); l.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); l.bind(('127.0.0.1', int(a[4:])))
l.listen(64)
while True: threading.Thread(target=handle, args=(l.accept()[0],), daemon=True).start()
