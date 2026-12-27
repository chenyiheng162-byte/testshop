#!/usr/bin/env python3
"""Asks a real Tor which circuit it uses for connections to one onion service (our own, made here and thrown away).
Usage: circuits.py CONNECT, where CONNECT is a program that connects with Socks5Client: CONNECT socks_port onion port"""
import binascii, pathlib, re, socket, subprocess as sp, sys, tempfile, threading, time
D = pathlib.Path(tempfile.mkdtemp()); SOCKS, CONTROL, PORT = 19052, 19053, 50881
echo = socket.create_server(('127.0.0.1', PORT)); kept = []
threading.Thread(target=lambda: [kept.append(echo.accept()) for _ in range(99)], daemon=True).start()
(D / 'torrc').write_text(f'DataDirectory {D}/data\nSocksPort 127.0.0.1:{SOCKS}\nControlPort 127.0.0.1:{CONTROL}\nCookieAuthentication 1\nLog notice file {D}/log\nHiddenServiceDir {D}/hs\nHiddenServicePort {PORT} 127.0.0.1:{PORT}\n')
tor = sp.Popen(['tor', '-f', D / 'torrc'], stdout=sp.DEVNULL)
end = time.time() + 300
while 'Bootstrapped 100%' not in (D / 'log').read_text() if (D / 'log').exists() else True:
    assert time.time() < end, 'no Tor'; time.sleep(1)
time.sleep(45); onion = (D / 'hs/hostname').read_text().strip()
c = socket.create_connection(('127.0.0.1', CONTROL)); f = c.makefile('rw', newline='')
def ask(q):
    f.write(q + '\r\n'); f.flush(); out = []
    while True:
        l = f.readline().rstrip(); out.append(l)
        if re.match(r'\d\d\d ', l): return '\n'.join(out)
assert ask('AUTHENTICATE ' + binascii.hexlify((D / 'data/control_auth_cookie').read_bytes()).decode()).startswith('250')
def circuits(): return re.findall(r'(\d+) SUCCEEDED (\d+) \S+\.onion', ask('GETINFO stream-status'))
def plain():
    s = socket.create_connection(('127.0.0.1', SOCKS), 120); s.sendall(b'\5\1\0'); assert s.recv(2) == b'\5\0'
    s.sendall(b'\5\1\0\3' + bytes([len(onion)]) + onion.encode() + PORT.to_bytes(2, 'big')); r = s.recv(10); assert r[1] == 0, r; return s
def retry(g):
    for i in range(5):
        try: return g()
        except Exception as e: print('again:', repr(e), flush=True); time.sleep(10)
    raise SystemExit('no connection')
def fixed():
    p = sp.Popen([sys.argv[1], str(SOCKS), onion, str(PORT)], stdout=sp.PIPE, text=True)
    line = next(l for l in iter(p.stdout.readline, '') if l.startswith(('connected', 'failed')))   # it stays connected
    if not line.startswith('connected'): raise OSError(line)
    programs.append(p)
    return p
programs = []; result = {}
for name, g in (('before (no password)', plain), ('Socks5Client', fixed)):
    old = dict(circuits()); hold = []
    for _ in range(3): hold.append(retry(g)); time.sleep(1)
    new = {k: v for k, v in circuits() if k not in old}; result[name] = list(new.values()); print(name, '3 connections, circuits:', result[name], flush=True)
tor.terminate()
for p in programs: p.kill()
a, b = result.values(); assert len(a) == 3 and len(set(a)) == 1, a; assert len(b) == 3 and len(set(b)) == 3, b
print('PASS: without a password one circuit, with Socks5Client a new one each time')
