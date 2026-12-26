#!/usr/bin/env python3
"""Starts a real neroshopd next to a pretend Tor SOCKS5 proxy with two pretend peers behind it.
No Tor, no internet: every .onion the daemon asks for is answered by this script.
usage: peer.py <neroshopd> [scenario ...]"""
import os, socket, struct, subprocess, sys, tempfile, threading, time, pathlib

SOCKS, IPC, P2P = 9052, 50880, 50881
SEEDS = ["testkdb44e3v5bh2svemcwnghh4ns372yzyzmqke65kahryoqb565pid", "k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd"]
PEER = "p" * 56
ME = "m" * 56
VERSION = None

# --- protobuf by hand (proto/message.proto) ---
def vint(n):
    o = b""
    while n > 127: o += bytes([n & 127 | 128]); n >>= 7
    return o + bytes([n])
def f(num, data): return vint(num << 3 | 2) + vint(len(data)) + data
def s(num, text): return f(num, text.encode())
def parse(b):
    r, i = {}, 0
    def rv():
        nonlocal i
        n = sh = 0
        while True:
            c = b[i]; i += 1; n |= (c & 127) << sh; sh += 7
            if c < 128: return n
    while i < len(b):
        k = rv()
        if k & 7 == 2: n = rv(); v = b[i:i + n]; i += n
        elif k & 7 == 0: v = rv()
        else: raise ValueError(k)
        r.setdefault(k >> 3, []).append(v)
    return r
def pmap(items): return {e[1][0].decode(): e.get(2, [b""])[0].decode("utf8", "replace") for e in map(parse, items)}
def query(name, args, tid=""):
    q = s(1, VERSION) + s(2, name) + b"".join(f(3, s(1, k) + s(2, v)) for k, v in args.items()) + (s(4, tid) if tid else b"")
    return f(1, q)
def reply(node_id, tid, nodes=()):
    p = f(1, s(1, "id") + s(2, node_id)) + b"".join(f(2, s(1, a) + vint(2 << 3) + vint(port)) for a, port in nodes)
    return f(2, s(1, VERSION) + f(2, p) + s(3, tid))
def frame(onion, port, payload):
    body = onion.encode() + struct.pack(">H", port) + payload
    return struct.pack(">I", len(body)) + body
def exactly(c, n):
    b = b""
    while len(b) < n:
        d = c.recv(n - len(b))
        if not d: raise EOFError
        b += d
    return b

class Net:
    def __init__(self):
        self.asked, self.queries, self.responses, self.daemon_port, self.inbound = [], [], [], None, {}
        self.srv = socket.socket()
        if os.name != "nt": self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", SOCKS)); self.srv.listen(50)
        threading.Thread(target=self.loop, daemon=True).start()
    def close(self):
        try: self.srv.shutdown(socket.SHUT_RDWR)  # on Linux close() alone leaves accept() listening
        except OSError: pass
        self.srv.close()
    def loop(self):
        while True:
            try: c, _ = self.srv.accept()
            except OSError: return
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()
    def serve(self, c):
        try:
            assert exactly(c, 3) == b"\x05\x01\x00"; c.sendall(b"\x05\x00")
            h = exactly(c, 5); host = exactly(c, h[4]).decode(); port = struct.unpack(">H", exactly(c, 2))[0]
            self.asked.append(host)
            if not host.endswith(".onion"): c.sendall(b"\x05\x04\x00\x01\0\0\0\0\0\0"); c.close(); return  # no internet here
            c.sendall(b"\x05\x00\x00\x01\0\0\0\0\0\0")
            while True:
                n = struct.unpack(">I", exactly(c, 4))[0]; b = exactly(c, n)
                self.handle(host[:56], b[:56].decode(), struct.unpack(">H", b[56:58])[0], b[58:])
        except (EOFError, OSError, AssertionError): pass
    def watch(self, c, me):  # PR 370 answers on the connection the query came in on
        c.settimeout(None)
        def read():
            try:
                while True:
                    n = struct.unpack(">I", exactly(c, 4))[0]; b = exactly(c, n)
                    self.same = getattr(self, "same", 0) + 1
                    self.handle(me, b[:56].decode(), struct.unpack(">H", b[56:58])[0], b[58:])
            except (EOFError, OSError, ValueError): pass
        threading.Thread(target=read, daemon=True).start()
        return c
    def to_daemon(self, onion, payload):  # what the hidden service of the daemon would receive
        c = self.inbound.get(onion)
        if c is None: c = self.inbound[onion] = self.watch(socket.create_connection(("127.0.0.1", self.daemon_port)), onion)
        c.sendall(frame(onion, P2P, payload))
    def handle(self, me, sender, sport, payload):
        self.daemon_port = sport
        m = parse(payload)
        if 1 in m:
            q = parse(m[1][0]); name = q[2][0].decode(); tid = q.get(4, [b""])[0].decode()
            self.queries.append((me, name))
            self.to_daemon(me, reply("0" * 64, tid, [(PEER + ".onion", P2P)] if name == "find_node" else []))
        if 2 in m: self.responses.append((me, parse(m[2][0]).get(3, [b""])[0].decode()))

def ipc(c, name, args):
    c.sendall(query(name, args)); c.settimeout(20)
    m = parse(c.recv(65536)); return m
def status(c):
    m = ipc(c, "get", {"key": "status"}); p = parse(parse(m[2][0])[2][0]); return pmap(p[1])

class Daemon:
    def __init__(self, exe, home, *args):
        env = dict(os.environ); env["LOCALAPPDATA"] = str(home); env["PYTHONUTF8"] = "1"
        base = home / "neroshop" if os.name == "nt" else pathlib.Path.home() / ".config/neroshop"
        hs = base / "tor/hidden_service_1"; hs.mkdir(parents=True, exist_ok=True); (hs / "hostname").write_text(ME + ".onion\n")
        self.logname = str(home / ("log%d.txt" % time.time_ns())); self.log = open(self.logname, "wb"); self.base = base
        self.p = subprocess.Popen([exe, *args], stdout=self.log, stderr=subprocess.STDOUT, env=env, cwd=str(home))
    def text(self): return open(self.logname, errors="replace").read()
    def stop(self):
        if self.p.poll() is None: self.p.kill()
        self.p.wait(); self.log.close()

results = []
def check(name, ok, note=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (" -- " + str(note) if note != "" else ""), flush=True)
def wait(fn, limit):
    t = time.time()
    while time.time() - t < limit:
        try:
            r = fn()
            if r: return r
        except OSError: pass
        time.sleep(0.2)
    return None
def connect(port): return socket.create_connection(("127.0.0.1", port), 3)

def scenario(exe, rst, taken):
    net = Net(); home = pathlib.Path(tempfile.mkdtemp(prefix="nero ü ")) if "unicode" in sys.argv else pathlib.Path(tempfile.mkdtemp(prefix="nero"))
    hold = None
    if taken: hold = socket.socket(); os.name != "nt" and hold.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); hold.bind(("127.0.0.1", P2P)); hold.listen(1)
    d = Daemon(exe, home)
    try:
        t = time.time(); c = wait(lambda: connect(IPC), 60)
        check("IPC port answers", bool(c), "%.1f s" % (time.time() - t))
        if not c: print(d.text()[-3000:]); return
        ok = wait(lambda: len(net.responses) >= 0 and (PEER, "ping") in net.queries, 60)
        check("SOCKS5: seeds pinged, find_node answered, new peer pinged", bool(ok), net.queries[:8])
        st = wait(lambda: (lambda x: x if int(x.get("connected_peers", 0)) >= 1 else None)(status(c)), 30) or status(c)
        check("IPC status", st.get("host", "").startswith(ME) and int(st["connected_peers"]) >= 1, {k: v for k, v in st.items() if k != "id"})
        port = int(st["port"])  # on Linux main skips a port that is still in TIME_WAIT from the run before
        check("P2P port" + (" (first one taken)" if taken else ""), port == P2P + taken if os.name == "nt" else P2P + taken <= port < P2P + 8, port)
        m = ipc(c, "get", {"key": "f" * 64}); check("IPC get of a missing key answers", 2 in m or 3 in m)
        # the daemon must answer a query that comes in from outside
        n = len(net.responses); net.to_daemon(PEER, query("ping", {"id": "1" * 64, "port": str(P2P)}, "tid-from-peer"))
        check("inbound ping answered through SOCKS5", bool(wait(lambda: (PEER, "tid-from-peer") in net.responses[n:], 30)))
        # more connections than a default Windows fd_set can hold
        many = [net.watch(connect(net.daemon_port), PEER) for _ in range(100)]; time.sleep(3)
        for i, x in enumerate(many): x.sendall(frame(PEER, P2P, query("ping", {"id": "1" * 64, "port": str(P2P)}, "many-%d" % i)))
        got = lambda: len({t for _, t in net.responses if t.startswith("many-")})
        wait(lambda: got() == 100, 40); check("100 open connections, all answered", got() == 100, got()); print("frames read back on inbound connections:", getattr(net, "same", 0), flush=True)
        for x in many: x.close()
        time.sleep(1); st2 = status(c); check("still alive after they closed", bool(st2.get("host")))
        if os.name == "nt":  # nobody else may take over the ports
            for port, addr in ((IPC, "127.0.0.1"), (IPC, "0.0.0.0")):
                x = socket.socket(); x.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try: x.bind((addr, port)); r = "bound"
                except OSError as e: r = e.winerror
                if r == "bound" and addr == "0.0.0.0":  # Windows allows this. Who gets the loopback connections?
                    x.listen(5); x.settimeout(2); y = connect(port)
                    try: x.accept()[0].close(); got_it = True
                    except socket.timeout: got_it = False
                    y.close(); check("second bind on 0.0.0.0:%d gets no loopback connection" % port, not got_it, "it got it" if got_it else "neroshopd kept it")
                else: check("port %d cannot be taken via %s" % (port, addr), r != "bound", r)
                x.close()
        if rst: c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if os.name == "nt" else "ii", 1, 0))
        t = time.time(); c.close()
        ok = wait(lambda: d.p.poll() is not None, 60)
        check("daemon exits when the client " + ("is killed" if rst else "closes"), bool(ok), "exit %s after %.1f s" % (d.p.poll(), time.time() - t))
    finally:
        d.stop(); net.close()
        for x in net.inbound.values(): x.close()
        if hold: hold.close()
        if not all(results): print("--- daemon log\n" + d.text()[-6000:])

def rpc(exe):
    net = Net(); home = pathlib.Path(tempfile.mkdtemp(prefix="nero")); d = Daemon(exe, home, "--rpc")
    try:
        def go():
            c = connect(50882); body = b'{"jsonrpc":"2.0","method":"nope","params":[],"id":1}'
            c.settimeout(10); c.sendall(b"POST / HTTP/1.1\r\nContent-Length: %d\r\n\r\n" % len(body) + body); return c.recv(4096)
        r = wait(go, 40); check("--rpc answers", bool(r) and r.startswith(b"HTTP/1.1"), r)
        if not results[-1]: print("--- daemon log\n" + d.text()[-2500:])
    finally: d.stop(); net.close()

if __name__ == "__main__":
    exe = os.path.abspath(sys.argv[1]); VERSION = os.environ["DHT_VERSION"]
    for i in range(int(os.environ.get("ROUNDS", "1"))):
        print("== round", i + 1)
        scenario(exe, False, False); scenario(exe, True, False); scenario(exe, False, True); 
        if os.name != "nt": time.sleep(65)  # the RPC port does not use SO_REUSEADDR on Linux, wait out TIME_WAIT
        rpc(exe)
    print("passed %d of %d" % (sum(results), len(results))); sys.exit(not all(results))
