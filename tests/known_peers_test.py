#!/usr/bin/env python3
"""Does a node find its way back into the network without a seed node?

Runs one real neroshopd against a scripted SAM bridge on 127.0.0.1. The seed node and the other
peers are part of the script, no I2P router and no I2P network is used. Linux, needs a built neroshopd:

    cp build/neroshopd /tmp/
    sudo unshare -mn sh -c 'ip link set lo up; mount -t tmpfs tmpfs /home; python3 tests/known_peers_test.py /tmp/neroshopd'

unshare gives it an empty /home, so that it never touches your own ~/.config/neroshop. TCP port 7656 and
UDP port 7655 are free there too. If /home is hidden like this, tests/ must not be below /home (copy the script).
"""
import base64, hashlib, os, pathlib, pty, pwd, re, shutil, signal, socket, sqlite3, subprocess, sys, tempfile, threading, time

SEED = 'pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p' # BOOTSTRAP_I2P_NODES
PORT = 50881
ANSI = re.compile(r'\x1b\[[0-9;]*m')


# --- just enough protobuf for proto/message.proto
def varint(n):
    out = b''
    while n > 127:
        out += bytes([n & 127 | 128]); n >>= 7
    return out + bytes([n])

def field(number, value):
    if isinstance(value, int): return varint(number << 3) + varint(value)
    value = value.encode() if isinstance(value, str) else value
    return varint(number << 3 | 2) + varint(len(value)) + value

def fields(data):
    out, i = [], 0
    def number():
        nonlocal i
        n = shift = 0
        while True:
            b = data[i]; i += 1; n |= (b & 127) << shift; shift += 7
            if b < 128: return n
    while i < len(data):
        key = number()
        if key & 7 == 0: out.append((key >> 3, number()))
        else:
            size = number(); out.append((key >> 3, data[i:i + size])); i += size
    return out


class Peer:
    """A node that only exists in this script"""
    def __init__(self, name, address=None, knows=()):
        self.name, self.online, self.knows, self.pings = name, True, list(knows), []
        self.destination = base64.b64encode(hashlib.shake_256(name.encode()).digest(384) + b'\5\0\4\0\7\0\0').decode().replace('+', '-').replace('/', '~')
        raw = base64.b64decode(self.destination.replace('-', '+').replace('~', '/'))
        self.private = base64.b64encode(raw + bytes(288)).decode().replace('+', '-').replace('/', '~') # as in i2p.key
        self.address = address or base64.b32encode(hashlib.sha256(raw).digest()).decode().lower().rstrip('=') + '.b32.i2p'

    def answer(self, message):
        kind, query = fields(message)[0]
        if kind != 1: return None # not a query
        query = fields(query); get = lambda n: [v for k, v in query if k == n]
        method = get(2)[0].decode()
        if method == 'ping': self.pings.append(time.time())
        payload = field(1, field(1, 'id') + field(2, hashlib.sha3_256(self.address.encode()).hexdigest()))
        if method == 'find_node':
            for address, port in self.knows: payload += field(2, field(1, address) + field(2, port))
        return field(2, field(1, get(1)[0]) + field(2, payload) + field(3, get(4)[0]))


class Bridge:
    """SAM bridge: one session (the daemon), the peers answer directly"""
    def __init__(self, peers):
        self.peers = {k: p for p in peers for k in (p.address, p.destination)}
        self.me, self.forward, self.asked = Peer('the daemon'), None, []
        self.tcp = socket.create_server(('127.0.0.1', 7656))
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.udp.bind(('127.0.0.1', 7655))
        for f in (self.accept, self.datagrams): threading.Thread(target=f, daemon=True).start()

    def accept(self):
        while True:
            connection = self.tcp.accept()[0]
            threading.Thread(target=self.control, args=(connection,), daemon=True).start()

    def control(self, connection):
        with connection, connection.makefile('rwb', buffering=0) as stream:
            try:
                for line in stream:
                    line = line.decode().strip(); arg = dict(x.split('=', 1) for x in line.split() if '=' in x)
                    if line.startswith('HELLO'): reply = 'HELLO REPLY RESULT=OK VERSION=3.1'
                    elif line.startswith('DEST GENERATE'): reply = f'DEST REPLY PUB={self.me.destination} PRIV={self.me.private}'
                    elif line.startswith('SESSION CREATE'):
                        self.forward = ('127.0.0.1', int(arg['PORT'])); reply = f"SESSION STATUS RESULT=OK DESTINATION={arg['DESTINATION']}"
                    elif line.startswith('NAMING LOOKUP'):
                        name = arg['NAME']; peer = self.peers.get(name)
                        value = self.me.destination if name in ('ME', self.me.private) else peer.destination if peer else None
                        reply = f'NAMING REPLY RESULT=OK NAME={name} VALUE={value}' if value else f'NAMING REPLY RESULT=KEY_NOT_FOUND NAME={name}'
                    else: continue
                    stream.write((reply + '\n').encode())
            except OSError: pass

    def datagrams(self):
        while True:
            header, message = self.udp.recvfrom(65536)[0].split(b'\n', 1)
            destination = header.decode().split()[2] if len(header.split()) > 2 else ''
            self.asked.append(destination); peer = self.peers.get(destination)
            if peer and peer.online and (reply := peer.answer(message)): self.send(peer, reply)

    def ping(self, peer):
        entry = lambda k, v: field(3, field(1, k) + field(2, v))
        query = field(2, 'ping') + entry('id', hashlib.sha3_256(peer.address.encode()).hexdigest()) + entry('port', str(PORT)) + field(4, 'from-' + peer.name)
        self.send(peer, field(1, query))

    def send(self, peer, message):
        self.udp.sendto(f'{peer.destination} FROM_PORT=0 TO_PORT=0\n'.encode() + message, self.forward)


class Daemon:
    def __init__(self, work, *options):
        self.start = time.time(); self.output = b''
        self.terminal, terminal = pty.openpty() # neroshopd writes its output in large blocks if it goes to a file
        self.process = subprocess.Popen([EXE, '--network=i2p', *options], cwd=work, stdout=terminal, stderr=terminal)
        os.close(terminal); threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            while data := os.read(self.terminal, 65536): self.output += data
        except OSError: pass # stopped
        os.close(self.terminal)

    def text(self): return ANSI.sub('', self.output.decode(errors='replace'))

    def finds(self, peer, seconds):
        """seconds until the peer was in the routing table, or None"""
        while time.time() - self.start < seconds:
            assert self.process.poll() is None, 'neroshopd has stopped:\n' + self.text()[-3000:]
            if f'{peer.address} added to routing table' in self.text(): return round(time.time() - self.start, 1)
            time.sleep(.1)
        return None

    def stop(self):
        self.process.send_signal(signal.SIGINT)
        try: self.process.wait(8)
        except subprocess.TimeoutExpired: self.process.kill(); self.process.wait()


def data_dir(work):
    if sys.platform == 'darwin': return work / '~/Library/Preferences/neroshop/datastore'
    return pathlib.Path('/home') / pwd.getpwuid(os.geteuid()).pw_name / '.config/neroshop/datastore'

def rows(data):
    with sqlite3.connect(data / 'data.sqlite3') as database:
        try: return database.execute('SELECT address FROM known_peers ORDER BY last_seen DESC, rowid DESC').fetchall()
        except sqlite3.OperationalError: return []

def main():
    results = []
    def check(what, ok, detail=''): results.append(ok); print('ok  ' if ok else 'FAIL', what, detail, flush=True)
    bob, carol, dave = Peer('bob'), Peer('carol'), Peer('dave'); liar = Peer('liar', knows=[(bob.address, PORT)])
    seed = Peer('seed', SEED, knows=[(bob.address, PORT)]); bob.knows = [(carol.address, PORT)]
    bridge = Bridge([seed, bob, carol, dave, liar])
    with tempfile.TemporaryDirectory() as directory:
        work = pathlib.Path(directory); data = data_dir(work)
        if data.exists(): sys.exit(f'{data} exists. Run this as described at the top of this file, so that it does not use your own data')
        def run(*options): return Daemon(work, *options)

        node = run(); t = node.finds(bob, 20)
        check('first start, seed node online: finds bob', t is not None, f'{t} s' if t else ''); node.stop()

        seed.online = False
        node = run(); t = node.finds(bob, 30)
        check('restart, seed node offline: finds bob again', t is not None, f'{t} s' if t else '')
        check('and carol, whom only bob knows', node.finds(carol, 40) is not None); node.stop()

        if RETRY: # needs join_until_connected() from #370
            bob.online = carol.online = False
            node = run(); time.sleep(22); early = node.finds(bob, 0); bob.online = True; back = time.time(); t = node.finds(bob, 90)
            check('everybody offline, bob comes back after 22 s', early is None and t is not None, f'{round(time.time() - back, 1)} s later' if t else ''); node.stop()

        # A peer that pings us while we are still waiting for the seed node must not stop us from using the list
        bob.online = carol.online = True
        node = run(); time.sleep(3); bridge.ping(bob); t = node.finds(carol, 60)
        check('seed node offline, bob pings us first: still finds carol', t is not None, f'{t} s' if t else ''); node.stop()

        # The seed node is back but only knows a newcomer: the saved peers must still be tried
        seed.online, seed.knows = True, [(dave.address, PORT)]
        node = run(); t = node.finds(dave, 30)
        check('seed node back, knows only dave: finds dave and also carol', t is not None and node.finds(carol, 60) is not None); node.stop()
        seed.online, seed.knows = False, [(bob.address, PORT)]

        # Nobody but the peers that have answered may get into the list
        bridge.asked.clear(); carol.online = seed.online = True
        fake = [('x' * 52 + '.b32.i2p', PORT), ('127.0.0.1', 80), ('bad\nname', PORT), (bridge.me.address, PORT)]
        seed.knows = [*fake, (bob.address, PORT)]
        node = run(); node.finds(bob, 60); node.stop(); saved = [a for a, in rows(data)]
        check('addresses that never answered are not saved', bool(saved) and set(saved) <= {bob.address, carol.address, dave.address}, f'{len(saved)} saved')

        seed.online = False; seed.knows = [(bob.address, PORT)]
        node = run('--no-peer-list') if NEW else run(); time.sleep(12); node.stop()
        check('--no-peer-list deletes the list', NEW and rows(data) == [] and all(bob.address.encode() not in p.read_bytes() for p in data.glob('data.sqlite3*')))

        # Databases from v0.0.3 and damaged ones
        seed.online = True
        for p in data.glob('data.sqlite3*'): p.unlink()
        with sqlite3.connect(data / 'data.sqlite3') as database: database.execute('CREATE TABLE hash_table(key TEXT, value TEXT, UNIQUE(key))')
        database.close(); node = run(); t = node.finds(bob, 20); node.stop()
        check('database of an older version: finds bob and saves him', t is not None and (bob.address,) in rows(data))
        for p in data.glob('data.sqlite3*'): p.unlink()
        (data / 'data.sqlite3').write_bytes(b'x' * 8192)
        node = run(); t = node.finds(bob, 20); node.stop()
        check('damaged database: still finds bob through the seed node', t is not None)
    print(f'{sum(results)} of {len(results)} passed'); sys.exit(0 if all(results) else 1)


if __name__ == '__main__':
    EXE = str(pathlib.Path(sys.argv[1]).resolve())
    RETRY = b'trying again in {} seconds' in pathlib.Path(EXE).read_bytes()
    NEW = b'no-peer-list' in pathlib.Path(EXE).read_bytes()
    main()
