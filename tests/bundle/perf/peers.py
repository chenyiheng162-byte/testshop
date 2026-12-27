"""Sits in front of the IPC port of one neroshopd (test only): peers.py CONFIG
SIMULATES listings that other nodes have. CONFIG (JSON, read again when it changes): remote = keys that our own node does
not have, offline = those whose seller does not answer, offline_ms, online_ms, up = false while there are no peers at all
(then every such request fails at once, as neroshopd does),
delay_ms = added to every request and to every reply. The value itself comes from our own database."""
import json, os, pathlib, socket, sys, threading, time
sys.path.insert(0, sys.argv[2]); from message_pb2 import DhtMessage
CONFIG = pathlib.Path(sys.argv[1]); cache = [None, {}]; lock = threading.Lock(); log = open(sys.argv[3], 'a', buffering=1)
def config():
    with lock:
        try: stamp = CONFIG.stat().st_mtime_ns
        except OSError: return {}
        if stamp != cache[0]:
            c = json.loads(CONFIG.read_text()); c['remote'], c['offline'] = set(c.get('remote', [])), set(c.get('offline', [])); cache[:] = [stamp, c]
        return cache[1]
def frame(sock, buf):
    while True:
        size, n = 0, 0
        for i in range(1, min(len(buf), 5)):
            n |= (buf[i] & 127) << (7 * (i - 1))
            if buf[i] < 128: size = i + 1 + n; break
        if size and len(buf) >= size: d = bytes(buf[:size]); del buf[:size]; return d
        x = sock.recv(65536)
        if not x: return None
        buf += x
def error():
    m = DhtMessage(); m.error.code = 1; m.error.message = 'Key not found'; return m.SerializeToString()
def serve(c):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, 36, 1) # SO_MARK 1: not redirected back to us
    try:
        s.connect(('127.0.0.1', 50880)); a, b = bytearray(), bytearray()
        while (d := frame(c, a)) is not None:
            wait = config().get('delay_ms', 0) / 1000; time.sleep(wait)
            q = DhtMessage.FromString(d).query; key = q.args.get('key', ''); conf = config()
            if q.query == 'get' and key in conf.get('remote', ()):
                if 'local' in q.args: c.sendall(error()); continue
                if not conf.get('up', True): log.write(f'{time.monotonic():.3f} down {key}\n'); c.sendall(error()); continue
                off = key in conf['offline']; log.write(f'{time.monotonic():.3f} {"offline" if off else "online"} {key}\n')
                time.sleep(conf['offline_ms' if off else 'online_ms'] / 1000)
                if off: c.sendall(error()); continue
            s.sendall(d); r = frame(s, b)
            if r is None: break
            time.sleep(wait); c.sendall(r)
    except OSError: pass
    for x in (s, c): x.close()
l = socket.socket(); l.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); l.bind(('127.0.0.1', 50999)); l.listen(64)
while True: threading.Thread(target=serve, args=(l.accept()[0],), daemon=True).start()
