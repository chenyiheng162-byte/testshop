#!/usr/bin/env python3
"""Offline SAM STREAM test. Set SAM_TEST_TCP=1 to exercise loopback TCP."""

import base64
import hashlib
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NETWORK = ROOT / "src/core/network"


class Bridge:
    """Use socket pairs by default, so the same script also runs in a sandbox."""

    tcp = os.environ.get("SAM_TEST_TCP") == "1"

    def __init__(self, count):
        self.parent = []
        self.child = []
        if self.tcp:
            self.listener = socket.socket()
            self.listener.bind(("127.0.0.1", 0))
            self.listener.listen(8)
            self.listener.settimeout(3)
        else:
            for _ in range(count):
                local, remote = socket.socketpair()
                local.settimeout(3)
                self.parent.append(local)
                self.child.append(remote)

    @classmethod
    def flags(cls):
        return [] if cls.tcp else ["-include", str(ROOT / "tests/image_stream_mock.hpp")]

    def accept(self):
        return self.listener.accept() if self.tcp else (self.parent.pop(0), None)

    def getsockname(self):
        return self.listener.getsockname() if self.tcp else ("127.0.0.1", 7656)

    def popen_args(self):
        if self.tcp:
            return {}
        fds = [s.fileno() for s in self.child]
        return dict(pass_fds=fds, env=dict(os.environ, TEST_SAM_SOCKETS=" ".join(map(str, fds))))

    def child_started(self):
        for sock in self.child:
            sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        if self.tcp:
            self.listener.close()
        self.child_started()
        for sock in self.parent:
            sock.close()


def identity(byte):
    public = bytes([byte]) * 384 + b"\x05\x00\x04\x00\x07\x00\x00"
    host = base64.b32encode(hashlib.sha256(public).digest()).decode().lower().rstrip("=")
    return (base64.b64encode(public, b"-~"), base64.b64encode(public + bytes(288), b"-~"),
            host + ".b32.i2p")


PUBLIC, SECRET, HOST = identity(0xfe)
PEER, _, REMOTE = identity(0xf9)


def hello(listener):
    connection, _ = listener.accept()
    connection.settimeout(3)
    stream = connection.makefile("rwb")
    connection.close()
    assert stream.readline() == b"HELLO VERSION MIN=3.1 MAX=3.3\n"
    stream.write(b"PING early\nHELLO RE")
    stream.flush()
    stream.write(b"PLY RESULT=OK VERSION=3.3\r\n")
    stream.flush()
    assert stream.readline() == b"PONG early\n"
    return stream


def script(listener, mode):
    with hello(listener) as control:
        if mode == "transfer":
            assert control.readline() == b"DEST GENERATE SIGNATURE_TYPE=7\n"
            control.write(b"DEST REPLY PUB=" + PUBLIC + b" PRIV=" + SECRET + b"\n")
            control.flush()
        create = control.readline()
        assert b"SESSION CREATE STYLE=STREAM " in create
        if mode == "download":
            assert b" DESTINATION=TRANSIENT SIGNATURE_TYPE=7 " in create
        else:
            assert b" DESTINATION=" + SECRET + b" " in create
        sid = re.search(rb" ID=([a-zA-Z0-9]+) ", create).group(1)
        control.write(b"SESSION STATUS RESULT=OK DESTINATION=" + SECRET + b"\nPING alive\n")
        control.flush()
        assert control.readline() == b"PONG alive\n"

        accept = b"STREAM ACCEPT ID=" + sid + b" SILENT=false\n"
        connect = b"STREAM CONNECT ID=" + sid + b" DESTINATION=" + PEER + b" SILENT=false\n"
        lookup = b"NAMING LOOKUP NAME=" + REMOTE.encode() + b"\n"
        found = b"NAMING REPLY RESULT=OK NAME=" + REMOTE.encode() + b" VALUE="
        ok = b"STREAM STATUS RESULT=OK\n"
        if mode == "lost":
            with hello(listener) as stream:
                assert stream.readline() == accept
                stream.write(ok + PEER + b"\n")
                stream.flush()
                assert stream.read(1) == b"x"
                control.close()
                assert stream.read(1) == b""
            return
        if mode == "download":
            with hello(listener) as stream:
                assert stream.readline() == lookup
                stream.write(found + PEER + b"\n")
            with hello(listener) as stream:
                assert stream.readline() == connect
                stream.write(ok)
            assert control.read(1) == b""
            return
        if mode == "transfer":
            incoming = outgoing = None
            for _ in range(3):
                stream = hello(listener)
                command = stream.readline()
                if command == lookup:
                    stream.write(found + PEER + b"\n")
                    stream.close()
                elif command == accept:
                    incoming = stream
                else:
                    assert command == connect
                    outgoing = stream
            with incoming, outgoing:
                outgoing.write(ok)
                outgoing.flush()
                payload = outgoing.read(65539)
                assert len(payload) == 65539
                # Coalesce the status, peer header and first application bytes.
                incoming.write(ok + PEER + b" FROM_PORT=0 TO_PORT=0\n" + payload[:7])
                incoming.flush()
                incoming.write(payload[7:])
                incoming.flush()
                outgoing.write(incoming.read(len(payload)))
            with hello(listener) as stream:
                assert stream.readline() == accept
                stream.write(ok + PEER + b"\nabc")
        else:
            for destination in (PUBLIC, PEER):
                with hello(listener) as stream:
                    assert stream.readline() == lookup
                    stream.write(found + destination + b"\n")
            with hello(listener) as stream:
                assert stream.readline() == connect
                stream.write(b"STREAM STATUS RESULT=CANT_REACH_PEER\n")
            with hello(listener) as stream:
                assert stream.readline() == accept
                stream.write(b"STREAM STATUS RESULT=OK " + b"x" * 9000 + b"\n")

        with hello(listener) as stream:
            assert stream.readline() == accept
            stream.write(ok)
            stream.flush()
            assert stream.read(1) == b""  # stop while waiting for a peer
        assert control.read(1) == b""


def run(executable, mode):
    with Bridge(8) as listener:
        cmd = [str(executable), mode, str(listener.getsockname()[1]), HOST, REMOTE]
        with subprocess.Popen(cmd, cwd=executable.parent, stdout=subprocess.PIPE,
                              **listener.popen_args()) as child:
            listener.child_started()
            try:
                if mode == "slow":
                    with listener.accept()[0] as stalled:
                        stalled.settimeout(3)
                        assert stalled.recv(128).startswith(b"HELLO VERSION")
                        assert stalled.recv(1) == b""
                elif mode != "bad-key":
                    script(listener, mode)
                assert child.wait(timeout=3) == 0
                assert SECRET not in child.stdout.read()
            finally:
                if child.poll() is None:
                    child.kill()
    print("PASS", mode)


def main():
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "image-stream"
        flags = shlex.split(os.environ.get("CPPFLAGS", ""))
        link = shlex.split(os.environ.get("LDFLAGS", ""))
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-pthread",
                        "-I", str(NETWORK), *flags, *Bridge.flags(), str(ROOT / "tests/image_stream_test.cpp"),
                        str(NETWORK / "image_stream.cpp"), *link, "-lcrypto", "-o", str(exe)],
                       check=True)
        key = Path(work) / "image.key"
        run(exe, "download")
        assert not key.exists()
        run(exe, "transfer")
        assert key.read_bytes() == SECRET and stat.S_IMODE(key.stat().st_mode) == 0o600
        run(exe, "restore")
        run(exe, "lost")
        run(exe, "slow")
        key.write_bytes(b"bad\nkey")
        run(exe, "bad-key")
        assert key.read_bytes() == b"bad\nkey"
        key.write_bytes(SECRET)
        key.chmod(0o644)
        run(exe, "bad-key")
        key.chmod(0o600)
        target = key.rename(Path(work) / "other.key")
        key.symlink_to(target)
        run(exe, "bad-key")
        assert target.read_bytes() == SECRET


if __name__ == "__main__":
    main()
