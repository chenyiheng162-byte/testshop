#!/usr/bin/env python3
"""Run both ends of an image transfer against a fake SAM bridge."""
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import time

from image_stream_test import Bridge, hello, PUBLIC, SECRET, PEER, HOST, ROOT


def relay(bridge, mode):
    with ExitStack() as stack:
        def stream():
            return stack.enter_context(hello(bridge))

        if mode == "early":
            time.sleep(0.05)  # Hold up startup until the provider requests an image.
        control = stream()
        create = control.readline()
        assert create.startswith(b"SESSION CREATE STYLE=STREAM ")
        assert b" DESTINATION=TRANSIENT SIGNATURE_TYPE=7 " in create
        control.write(b"SESSION STATUS RESULT=OK\n")
        control.flush()
        client = re.search(rb" ID=([a-z2-7]+) ", create).group(1)
        publisher = None
        source = sink = None
        for _ in range(4):
            channel = stream()
            command = channel.readline()
            if command == b"DEST GENERATE SIGNATURE_TYPE=7\n":
                assert mode == "publish"
                channel.write(b"DEST REPLY PUB=" + PUBLIC + b" PRIV=" + SECRET + b"\n")
                channel.flush()
                command = channel.readline()
            if command.startswith(b"SESSION CREATE STYLE=STREAM "):
                assert b" DESTINATION=" + SECRET + b" " in command
                publisher = re.search(rb" ID=([a-z2-7]+) ", command).group(1)
                assert publisher != client
                channel.write(b"SESSION STATUS RESULT=OK\n")
            elif command == b"NAMING LOOKUP NAME=" + HOST.encode() + b"\n":
                channel.write(b"NAMING REPLY RESULT=OK VALUE=" + PUBLIC + b"\n")
            elif publisher and command == b"STREAM ACCEPT ID=" + publisher + b" SILENT=false\n":
                source = channel
                source.write(b"STREAM STATUS RESULT=OK\n" + PEER + b"\n")
            else:
                assert command == b"STREAM CONNECT ID=" + client + b" DESTINATION=" + PUBLIC + b" SILENT=false\n"
                sink = channel
                sink.write(b"STREAM STATUS RESULT=OK\n")
            channel.flush()

        query = sink.read(68)
        expected = bytes(i % 251 for i in range(524288 + 317))
        assert query == b"NSI1" + hashlib.sha3_256(expected).hexdigest().encode()
        source.write(query)
        source.flush()
        size = source.read(4)
        assert len(size) == 4
        length = int.from_bytes(size, "big")
        assert length == (0 if mode == "missing" else len(expected))
        body = source.read(length)
        assert body == expected[:length]
        sink.write(size + body)
        sink.flush()
        # Keep both control sockets up until the requester closes its stream.
        assert sink.read(1) == b""


def run(exe, mode):
    with Bridge(6) as bridge:
        args = [str(exe), str(bridge.getsockname()[1]), HOST, mode]
        with subprocess.Popen(args, cwd=exe.parent, **bridge.popen_args()) as child:
            bridge.child_started()
            try:
                relay(bridge, mode)
                assert child.wait(timeout=5) == 0
            finally:
                if child.poll() is None:
                    child.kill()
    print("PASS image service", mode)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "image-service"
        flags = shlex.split(os.environ.get("CPPFLAGS", ""))
        link = shlex.split(os.environ.get("LDFLAGS", ""))
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-pthread",
                        "-DFMT_HEADER_ONLY", "-Isrc", "-isystem", "external/fmt/include",
                        "-isystem", "external/json/single_include", *flags, *Bridge.flags(),
                        "tests/image_service.cpp", "src/core/crypto/sha3.cpp",
                        "src/core/protocol/p2p/image_protocol.cpp", "src/core/network/image_stream.cpp",
                        "src/gui/image_service.cpp", *link, "-lcrypto", "-lsqlite3", "-o", str(exe)],
                       check=True, cwd=ROOT)
        run(exe, "publish")
        run(exe, "restart")
        run(exe, "early")
        (exe.parent / "shared.sqlite3").unlink()
        run(exe, "missing")


if __name__ == "__main__":
    main()
