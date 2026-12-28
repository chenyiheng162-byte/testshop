#!/usr/bin/env python3
"""Run the packaged daemon against a loopback SOCKS proxy and two local peers."""
import contextlib
import errno
import hashlib
import os
import pathlib
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

if not __debug__:
    raise RuntimeError("These tests require Python assertions")

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOCKS, IPC, P2P, RPC = 9052, 50880, 50881, 50882
CONFIG = (ROOT / "src/neroshop_config.hpp").read_text(encoding="utf-8")
SEEDS = re.findall(r'"([a-z2-7]{56})\.onion"', CONFIG)
PEERS = ["p" * 56, "q" * 56]
ME = "m" * 56
VERSION = re.search(r'#define NEROSHOP_DHT_VERSION "(.*?)"',
                    (ROOT / "src/core/version.hpp").read_text(encoding="utf-8"))[1]

# --- protobuf by hand (proto/message.proto) ---
def vint(n):
    o = b""
    while n > 127:
        o += bytes([n & 127 | 128])
        n >>= 7
    return o + bytes([n])


def f(num, data):
    return vint(num << 3 | 2) + vint(len(data)) + data


def s(num, text):
    return f(num, text.encode())


def parse(b):
    r, i = {}, 0

    def rv():
        nonlocal i
        n = sh = 0
        while True:
            c = b[i]
            i += 1
            n |= (c & 127) << sh
            sh += 7
            if c < 128:
                return n

    while i < len(b):
        k = rv()
        if k & 7 == 2:
            n = rv()
            assert n <= len(b) - i
            v = b[i:i + n]
            i += n
        elif k & 7 == 0:
            v = rv()
        else:
            raise ValueError(k)
        r.setdefault(k >> 3, []).append(v)
    return r


def pmap(items):
    return {e[1][0].decode(): e.get(2, [b""])[0].decode("utf8", "replace") for e in map(parse, items)}


def query(name, args, tid):
    q = s(1, VERSION) + s(2, name) + b"".join(f(3, s(1, k) + s(2, v)) for k, v in args.items()) + s(4, tid)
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
        if not d:
            raise EOFError
        b += d
    return b


def receive_ipc(c):
    # DhtMessage contains exactly one length-delimited field. Never assume one recv per message.
    tag = exactly(c, 1)
    assert tag in (b"\x12", b"\x1a"), tag
    size = 0
    for shift in range(0, 28, 7):
        byte = exactly(c, 1)[0]
        size |= (byte & 127) << shift
        if byte < 128:
            assert size <= 2**20
            return tag[0] >> 3, parse(exactly(c, size))
    raise ValueError("Invalid IPC length")


def status(c):
    c.sendall(query("get", {"key": "status"}, "status"))
    tag, response = receive_ipc(c)
    assert tag == 2 and response[3] == [b"status"]
    payload = parse(response[2][0])
    data = pmap(payload[1])
    data["peers"] = {(node[1][0].decode(), node[2][0]) for node in map(parse, payload.get(2, []))}
    return data


def connect(port):
    return socket.create_connection(("127.0.0.1", port), 15)


def wait(fn, limit=45):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        answer = fn()
        if answer:
            return answer
        time.sleep(0.2)
    raise TimeoutError(fn)


def receive_frame(c):
    length, = struct.unpack(">I", exactly(c, 4))
    assert 58 < length <= 2**20
    body = exactly(c, length)
    assert body[:56] == ME.encode()
    return struct.unpack(">H", body[56:58])[0], parse(body[58:])


def ping(c, peer, tid):
    node_id = hashlib.sha3_256((peer + ".onion").encode()).hexdigest()
    c.sendall(frame(peer, P2P, query("ping", {"id": node_id, "port": str(P2P)}, tid)))


def expect_pong(c, port, tid):
    sender_port, msg = receive_frame(c)
    assert sender_port == port and parse(msg[2][0])[3] == [tid.encode()], tid


class Net:
    def __init__(self, auth):
        self.auth = auth
        self.queries = []
        self.errors = []
        self.srv = socket.socket()
        if os.name != "nt":
            self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", SOCKS))
        self.srv.listen(50)
        threading.Thread(target=self.loop, daemon=True).start()

    def close(self):
        with contextlib.suppress(OSError):
            self.srv.shutdown(socket.SHUT_RDWR)
        self.srv.close()

    def loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(c,), daemon=True).start()

    def serve(self, c):
        with c:
            try:
                # TorManager also probes the port with an empty connection.
                c.settimeout(90)
                assert exactly(c, 4) == b"\x05\x02\x00\x02"
                c.sendall(b"\x05\x02" if self.auth else b"\x05\x00")
                if self.auth:
                    assert exactly(c, 1) == b"\x01"
                    assert exactly(c, exactly(c, 1)[0]) == b"neroshop"
                    assert exactly(c, exactly(c, 1)[0])
                    c.sendall(b"\x01\x00")
                assert exactly(c, 4) == b"\x05\x01\x00\x03"
                host = exactly(c, exactly(c, 1)[0]).decode()
                assert host in [p + ".onion" for p in SEEDS + PEERS], host
                assert struct.unpack(">H", exactly(c, 2))[0] == P2P
                c.sendall(b"\x05\x00\x00\x01" + bytes(6))
                while True:
                    _, msg = receive_frame(c)
                    q = parse(msg[1][0])
                    name = q[2][0].decode()
                    self.queries.append((host[:56], name))
                    nodes = [(p + ".onion", P2P) for p in PEERS] if name == "find_node" else []
                    answer = reply(hashlib.sha3_256(host.encode()).hexdigest(), q[4][0].decode(), nodes)
                    c.sendall(frame(host[:56], P2P, answer))
            except (EOFError, ConnectionError):
                pass
            except Exception as error:
                self.errors.append(repr(error))


@contextlib.contextmanager
def daemon(exe, auth, *args):
    net = Net(auth)
    try:
        with tempfile.TemporaryDirectory(prefix="nero ü 测试 ") as tmp:
            home = pathlib.Path(tmp)
            base = home / "neroshop" if os.name == "nt" else pathlib.Path.home() / ".config/neroshop"
            hs = base / "tor/hidden_service_1"
            hs.mkdir(parents=True, exist_ok=True)
            (hs / "hostname").write_text(ME + ".onion\n")
            with (home / "daemon.log").open("w+b") as log:
                process = subprocess.Popen([exe, *args], stdout=log, stderr=subprocess.STDOUT,
                                           env=dict(os.environ, LOCALAPPDATA=tmp), cwd=tmp)
                try:
                    yield process, net
                    assert not net.errors, net.errors
                except BaseException:
                    log.seek(0)
                    print(log.read().decode("utf-8", "replace"), net.errors)
                    raise
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait(15)
    finally:
        net.close()


def ready(process, port):
    def attempt():
        assert process.poll() is None, process.returncode
        try:
            return connect(port)
        except OSError:
            return None
    return wait(attempt)


def check_bind(addr):
    with socket.socket() as other:
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            other.bind((addr, IPC))
        except OSError as error:
            assert error.winerror in (10013, 10048), error
            return
        assert addr == "0.0.0.0", "IPC port taken"
        other.listen()
        other.settimeout(2)
        with connect(IPC) as probe:
            try:
                other.accept()[0].close()
            except socket.timeout:
                assert status(probe)["host"].startswith(ME)
                return
            raise AssertionError("Wildcard listener received the IPC connection")


def scenario(exe, rst=False, taken=False):
    print("Scenario", dict(reset=rst, occupied=taken))
    with contextlib.ExitStack() as stack:
        if taken:
            hold = stack.enter_context(socket.socket())
            if os.name != "nt":
                hold.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            hold.bind(("127.0.0.1", P2P))
            hold.listen()
        process, net = stack.enter_context(daemon(exe, rst))
        with ready(process, IPC) as c:
            assert SEEDS
            expected = [(seed, op) for seed in SEEDS for op in ("ping", "find_node")]
            expected += [(peer, "ping") for peer in PEERS]
            wait(lambda: net.errors or all(item in net.queries for item in expected))
            assert not net.errors, net.errors
            advertised = {(peer + ".onion", P2P) for peer in PEERS}
            wait(lambda: advertised <= status(c)["peers"])
            st = status(c)
            assert int(st["connected_peers"]) >= 2 and st["host"] == ME + ".onion", st
            port = int(st["port"])
            assert port == P2P + taken, port
            print("PASS SOCKS5, discovery, IPC status and P2P port", port)
            c.sendall(query("get", {"key": "f" * 64}, "missing"))
            tag, error = receive_ipc(c)
            assert tag == 3 and error[1] == [11] and 4 not in error, error  # RetrieveFailed, no tid
            first = query("get", {"key": "status"}, "first")
            c.sendall(first[:1])
            with connect(IPC) as second:
                assert status(second)["host"] == st["host"]
            c.sendall(first[1:] + query("get", {"key": "status"}, "second"))
            for tid in (b"first", b"second"):
                assert receive_ipc(c)[1][3] == [tid]
            print("PASS missing key, concurrent clients, split and coalesced IPC frames")
            with connect(port) as inbound:
                ping(inbound, PEERS[0], "tid-from-peer")
                expect_pong(inbound, port, "tid-from-peer")
            with contextlib.ExitStack() as clients:
                many = [clients.enter_context(connect(port)) for _ in range(100)]
                for i, client in enumerate(many):
                    ping(client, PEERS[i % 2], f"many-{i}")
                for i, client in enumerate(many):
                    expect_pong(client, port, f"many-{i}")
            assert status(c)["host"] == st["host"]
            print("PASS same-connection responses on 100 simultaneous connections")
            if os.name == "nt":
                for addr in ("127.0.0.1", "0.0.0.0"):
                    check_bind(addr)
                print("PASS IPC port ownership")
            if rst:
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                             struct.pack("hh" if os.name == "nt" else "ii", 1, 0))
        assert process.wait(60) == 0
        print("PASS daemon exit after last client disconnected")


def rpc(exe):
    # The occupied-port case just used the RPC port for P2P. Linux may still have it in TIME_WAIT.
    def available():
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", RPC))
            except OSError as error:
                if error.errno != errno.EADDRINUSE:
                    raise
                return False
            return True

    if os.name != "nt":
        wait(available, 70)
    with daemon(exe, False, "--rpc") as (process, net):
        with ready(process, RPC) as c:
            body = b'{"jsonrpc":"2.0","method":"nope","params":[],"id":1}'
            c.sendall(b"POST / HTTP/1.1\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
            assert exactly(c, 8) == b"HTTP/1.1"
            print("PASS RPC")


if __name__ == "__main__":
    exe = str(pathlib.Path(sys.argv[1]).resolve(strict=True))
    rounds = int(os.environ.get("ROUNDS", "1"))
    assert rounds > 0
    if os.name != "nt" and [name for _, name in socket.if_nameindex()] != ["lo"]:
        raise RuntimeError("Run in a network namespace with only loopback")
    for i in range(rounds):
        print("Round", i + 1)
        scenario(exe)
        scenario(exe, rst=True)
        scenario(exe, taken=True)
        rpc(exe)
