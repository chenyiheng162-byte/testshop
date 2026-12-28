"""Private two-daemon transport for separate, loopback-only network stacks.

The only SOCKS destinations accepted here are labels. The compiled bootstrap
label terminates at the in-process seed. Peer traffic goes through the job's
private scratch directory as complete, unmodified beta DHT frames. Never
publish that directory. Neither endpoint resolves names or dials a peer.
"""
import collections
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import threading
import time

IP = "127.0.0.1"
SOCKS = 9052
P2P = 50881
LIMIT = 4 * 1024 * 1024
VERSION = b"1.0"
# Compare as bytes only. Never supply a SOCKS request's hostname to a socket.
BOOT_LABEL = b"k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion"
HOST = {"linux": b"l" * 56 + b".onion", "windows": b"w" * 56 + b".onion"}
METHODS = {b"ping", b"find_node", b"get", b"put", b"remove", b"map", b"get_providers"}


def _varint(n):
    out = bytearray()
    while n >= 128:
        out.append(128 | (n & 127))
        n >>= 7
    out.append(n)
    return bytes(out)


def _field(index, data):
    return _varint(index * 8 + 2) + _varint(len(data)) + data


def _fields(data):
    """Read only the length-delimited envelope headers in proto/message.proto."""
    i = 0
    while i < len(data):
        key = data[i]
        i += 1
        if key >= 128 or key < 8 or key & 7 != 2:
            raise ValueError("unexpected protobuf tag")
        n = 0
        for shift in range(0, 32, 7):
            if i >= len(data):
                raise ValueError("truncated varint")
            part = data[i]
            i += 1
            n |= (part & 127) << shift
            if part < 128:
                break
        else:
            raise ValueError("oversized varint")
        if n > len(data) - i:
            raise ValueError("truncated field")
        yield key >> 3, data[i:i+n]
        i += n


def _header(payload):
    (kind, content), = _fields(payload)
    if kind == 3:
        return "error", b"", b""
    if kind not in (1, 2):
        raise ValueError("invalid DHT message")
    header = dict(_fields(content))
    if header.get(1) != VERSION:
        raise ValueError("unexpected DHT version")
    if kind == 1:
        method = header.get(2)
        if method not in METHODS:
            raise ValueError("unexpected query")
        return "query", method, header.get(4, b"")
    return "response", b"", header.get(3, b"")


def _frame(host, port, payload):
    return struct.pack(">I56sH", len(payload) + 58, host[:56], port) + payload


def _parse(frame, expected):
    if not 62 < len(frame) <= LIMIT + 4:
        raise ValueError("invalid frame size")
    size, host, port = struct.unpack_from(">I56sH", frame)
    if size != len(frame) - 4 or host != expected[:56] or not P2P <= port < P2P + 8:
        raise ValueError("invalid frame origin")
    return port, _header(frame[62:])


def _seed_reply(header, other):
    kind, method, tid = header
    if kind != "query" or method not in (b"ping", b"find_node") or not tid:
        raise ValueError("unsupported seed request")
    data = _field(1, _field(1, b"id") + _field(2, b"0" * 64))
    if method == b"find_node" and other:
        data += _field(2, _field(1, other) + b"\x10" + _varint(P2P))
    response = _field(2, _field(1, VERSION) + _field(2, data) + _field(3, tid))
    return _frame(BOOT_LABEL, P2P, response)


def _read(conn, n):
    data = bytearray()
    while len(data) < n:
        part = conn.recv(n - len(data))
        if not part:
            raise EOFError
        data.extend(part)
    return bytes(data)


def _destination(conn):
    version, count = _read(conn, 2)
    if version != 5 or 0 not in _read(conn, count):
        conn.sendall(b"\x05\xff")
        raise ValueError("invalid greeting")
    conn.sendall(b"\x05\x00")
    if _read(conn, 4) != b"\x05\x01\x00\x03":
        return None, None
    host = _read(conn, _read(conn, 1)[0])
    return host, int.from_bytes(_read(conn, 2), "big")


def _lookup(key):
    """A fresh nonexistent key makes beta ask its routing table for providers."""
    arg = _field(1, b"key") + _field(2, key)
    query = _field(1, VERSION) + _field(2, b"get") + _field(3, arg) + _field(4, b"probe")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conn:
        conn.settimeout(8)
        conn.connect((IP, 50880))
        conn.sendall(_field(1, query))
        # A missing key returns a small Error whether a peer answered or not.
        # Check it here, then use the actual DHT traffic as the link evidence.
        tag, length = _read(conn, 2)
        return (tag == 26 and length < 128 and
                _field(2, b"Key not found") in _read(conn, length))


class Peer:
    """Use a fresh shared directory per run. Keep this object across restarts."""

    def __init__(self, cfg: Path, shared: Path, side: str):
        self.hostname = cfg / "tor" / "hidden_service_1" / "hostname"
        self.host = HOST[side]
        other = "windows" if side == "linux" else "linux"
        self.other = HOST[other]
        self.outbox, self.inbox = shared / side, shared / other
        self.epoch = None
        self.lock = threading.RLock()
        self.frames = []
        self.counts = dict(sent=0, received=0, denied=0, dropped=0,
                           seed_replies=0, roundtrips=0)
        self.requests = collections.Counter()
        self.pending = {}
        self.probe_key = self.probe_tid = self.probe_state = None
        self.error = ""
        self.listener = self.sink = self.port = None
        self.streams = set()
        self.done = threading.Event()

    def _note(self, event, header=None):
        """Frame order without any content: kind, method and a short transaction id."""
        if len(self.frames) < 300:
            kind, method, tid = header or ("", b"", b"")
            self.frames.append([round(time.time(), 3), event, kind,
                                method.decode("ascii", "replace"), tid.hex()[:12]])

    def stats(self):
        with self.lock:
            return dict(self.counts, offline=self.epoch is None, error=self.error,
                        requests=dict(self.requests))

    def probe(self, connected=True):
        """Only call with the GUI connected. Checks one specific lookup in flight."""
        with self.lock:
            if self.probe_key or self.error or self.done.is_set():
                return False
            self.probe_key = secrets.token_hex(32).encode("ascii")
            self.probe_tid = self.probe_state = None
        try:
            if not _lookup(self.probe_key):
                return False
            with self.lock:
                return self.probe_state == ("answered" if connected else "dropped")
        except (OSError, EOFError):
            return False
        finally:
            with self.lock:
                self.probe_key = None

    def _remote(self):
        return next((p.name for p in self.inbox.glob("up-*")
                     if re.fullmatch(r"up-[a-f0-9]{16}", p.name)), None)

    def offline(self, value):
        # Each transition back online gets a fresh generation. A delayed file
        # from either side of a partition cannot be replayed after recovery.
        with self.lock:
            if value and self.epoch:
                (self.outbox / self.epoch).unlink()
                self.epoch = None
                self.pending.clear()
            elif not value and not self.epoch:
                epoch = "up-" + secrets.token_hex(8)
                (self.outbox / epoch).touch(exist_ok=False)
                self.epoch = epoch

    def start(self):
        self.hostname.parent.mkdir(parents=True, exist_ok=True)
        with self.hostname.open("xb") as f:
            f.write(self.host + b"\n")
        self.outbox.mkdir(parents=True)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.listener.bind((IP, SOCKS))
        self.listener.listen(32)
        self.listener.settimeout(.25)
        self.offline(False)
        for target in (self._accept, self._receive):
            threading.Thread(target=self._guard, args=(target,), daemon=True).start()

    def stop(self):
        with self.lock:
            self.done.set()
            self.offline(True)
            if self.listener:
                self.listener.close()
            for conn in self.streams:
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                conn.close()

    def _guard(self, target, *args):
        try:
            target(*args)
        except Exception as exc:
            with self.lock:
                if not self.done.is_set():
                    self.error = target.__name__ + ": " + type(exc).__name__
                    self.stop()

    def _accept(self):
        while not self.done.is_set():
            try:
                conn, _ = self.listener.accept()
            except socket.timeout:
                continue
            with self.lock:
                self._watch(conn, False)

    def _watch(self, conn, inbound):
        if self.done.is_set() or len(self.streams) >= 32:
            conn.close()
            self.counts["denied"] += 1
            return
        self.streams.add(conn)
        threading.Thread(target=self._guard, args=(self._session, conn, inbound),
                         daemon=True).start()

    def _session(self, conn, inbound):
        try:
            seed = False
            if not inbound:
                conn.settimeout(5)
                dest = _destination(conn)
                seed = dest == (BOOT_LABEL, P2P)
                if not seed and not (dest[0] == self.other and P2P <= dest[1] < P2P + 8):
                    conn.sendall(b"\x05\x04\x00\x01" + bytes(6))
                    raise ValueError("refused destination")
                conn.sendall(b"\x05\x00\x00\x01" + bytes(6))
            conn.settimeout(90)
            while not self.done.is_set():
                prefix = _read(conn, 4)
                n = int.from_bytes(prefix, "big")
                if not 58 < n <= LIMIT:
                    raise ValueError("invalid frame length")
                frame = prefix + _read(conn, n)
                port, header = _parse(frame, self.host)
                with self.lock:
                    if seed:
                        if self.port is None:
                            # Only now can the other side reach this daemon.
                            (self.outbox / "ready").touch()
                            self._note("local daemon greeted seed", header)
                        self.port = port
                        if not self.epoch:
                            self.counts["dropped"] += 1
                            continue
                        # A query dropped before the daemon listens would make the
                        # asking node skip this one until its next heartbeat.
                        connected = self._remote() and (self.inbox / "ready").is_file()
                        conn.sendall(_seed_reply(header, self.other if connected else None))
                        self.counts["seed_replies"] += 1
                    else:
                        self._publish(frame, header)
        except ValueError:
            with self.lock:
                self.counts["denied"] += 1
        except (EOFError, ConnectionError, socket.timeout):
            pass  # Includes TorManager's connect-and-close startup check.
        except OSError:
            if conn.fileno() != -1:
                raise
        finally:
            with self.lock:
                if self.sink is conn:
                    self.sink = None
                self.streams.discard(conn)
                conn.close()

    def _publish(self, frame, header):
        remote = self._remote()
        kind, method, tid = header
        if method == b"get_providers" and tid and self.probe_key and self.probe_key in frame:
            self.probe_tid = tid
            self.probe_state = "sent" if remote and self.epoch else "dropped"
        if not remote or not self.epoch:
            self.counts["dropped"] += 1
            self._note("drop: publish while offline", header)
            return
        self._note("publish", header)
        seq = self.counts["sent"] + 1
        name = f"{seq:016d}.{self.epoch}.{remote}"
        temp = self.outbox / (name + ".tmp")
        with temp.open("xb") as f:
            f.write(frame)
        temp.rename(self.outbox / (name + ".pkt"))
        self.counts["sent"] = seq
        if kind == "query":
            self.requests[method.decode("ascii")] += 1
            now = time.monotonic()
            self.pending = {key: t for key, t in self.pending.items() if now - t <= 5}
            if tid:
                self.pending[tid] = now

    def _receive(self):
        while not self.done.wait(.025):
            self._drain()

    def _drain(self):
        for packet in sorted(self.inbox.glob("*.pkt")):
            with self.lock:
                if self.done.is_set():
                    return
                remote = self._remote()
                parts = packet.name.split(".")
                if not remote or not self.epoch or parts[1:] != [remote, self.epoch, "pkt"]:
                    self.counts["dropped"] += 1
                    self._note("drop: stale packet")
                else:
                    if packet.is_symlink() or not packet.is_file():
                        raise ValueError("invalid packet file")
                    with packet.open("rb") as f:
                        self._deliver(f.read(LIMIT + 5))
                packet.unlink()

    def _deliver(self, frame):
        _, header = _parse(frame, self.other)
        kind, _, tid = header
        if self.port is None:
            self.counts["dropped"] += 1
            self._note("drop: local daemon not up", header)
            return
        try:
            if self.sink is None:
                # The daemon replies on the inbound stream. Read those replies
                # back into the reverse queue too. Only the local port from the
                # local daemon's seed greeting is used, never a packet's target.
                self.sink = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self.sink.settimeout(2)
                self.sink.connect((IP, self.port))
                self._note("new inbound connection")
                self._watch(self.sink, True)
            self.sink.sendall(frame)
        except OSError:
            self.counts["dropped"] += 1
            self._note("drop: delivery failed", header)
            if self.sink:
                self.sink.close()
                self.sink = None
            return
        self.counts["received"] += 1
        self._note("deliver", header)
        if kind == "response" and tid and tid in self.pending:
            if time.monotonic() - self.pending.pop(tid) <= 5:
                self.counts["roundtrips"] += 1
                if self.probe_tid == tid and self.probe_state == "sent":
                    self.probe_state = "answered"
