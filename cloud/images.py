"""Run via cloud/run.sh. A private seed introduces two real neroshopd processes."""
import asyncio
import base64
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import zlib

LOOPBACK = "127.0.0.1"
SEED, SELLER, BUYER = (letter * 56 + ".onion" for letter in "sab")
PORTS = {SEED: 50881, SELLER: 50882, BUYER: 50883}
BLOCK = 96 * 1024


def fixture(root):
    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data))

    rgb = (b"\0" + bytes(range(240)) * 10) * 800
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!IIBBBBB", 800, 800, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rgb, 0)) + chunk(b"IEND", b""))
    size = 512 * 1024
    pieces = [hashlib.sha3_256(png[i:i+size]).hexdigest() for i in range(0, len(png), size)]
    image = dict(id=0, name=hashlib.sha3_256(b"photo").hexdigest() + ".png",
                 size=len(png), piece_size=size, pieces=pieces)
    value = json.dumps(dict(metadata="listing", id="example", seller_id="fixture",
                            product=dict(images=[image])))
    listing = hashlib.sha3_256(value.encode()).hexdigest()
    key = f"image:{listing}:{len(png)}:{size}:" + ":".join(pieces)
    store = root / SELLER / "datastore"
    path = store / "listings" / listing / image["name"]
    path.parent.mkdir(parents=True)
    path.write_bytes(png)
    db = sqlite3.connect(store / "data.sqlite3")
    try:
        db.execute("CREATE TABLE hash_table(key TEXT UNIQUE, value TEXT)")
        db.execute("INSERT INTO hash_table VALUES (?, ?)", (listing, value))
        db.commit()
    finally:
        db.close()
    return listing, key, png


async def request(stream, method, **args):
    reader, writer = stream
    msg = DhtMessage()
    msg.query.version, msg.query.query, msg.query.tid = "1.0", method, "test"
    msg.query.args.update(args)
    writer.write(msg.SerializeToString())
    await writer.drain()
    # IPC uses the protobuf oneof's own tag and varint length.
    header = await reader.readexactly(1)
    length = 0
    for shift in range(0, 28, 7):
        header += await reader.readexactly(1)
        length |= (header[-1] & 127) << shift
        if header[-1] < 128:
            break
    assert header[-1] < 128 and 0 < length <= 3 * 1024 * 1024
    reply = DhtMessage.FromString(header + await reader.readexactly(length))
    if reply.HasField("error"):
        return None
    assert reply.HasField("response") and reply.response.tid == msg.query.tid
    return reply.response.response


async def exercise(root, processes, proxy):
    listing, key, png = fixture(root)

    async def start(host):
        directory = root / host
        directory.mkdir(exist_ok=True)
        ipc = 51000 + len(processes)
        env = dict(os.environ, TEST_HOST=host, TEST_IPC=str(ipc),
                   TEST_PORT=str(PORTS[host]), HOME=str(directory))
        with (directory / "output.log").open("ab") as output:
            proc = subprocess.Popen([root / "neroshopd"], cwd=directory, env=env,
                                    stdout=output, stderr=subprocess.STDOUT)
        processes.append(proc)
        for port in ([PORTS[host]] if host == SEED else [PORTS[host], ipc]):
            while True:
                assert proc.poll() is None, f"{host} failed to start"
                try:
                    stream = await asyncio.open_connection(LOOPBACK, port)
                    break
                except ConnectionRefusedError:
                    await asyncio.sleep(0.1)
            if port == ipc:
                return stream  # Keep IPC open or the daemon exits after two seconds.
            stream[1].close()

    async def image(stream, local=False):
        reply = await request(stream, "get", key=key, **({"local": "1"} if local else {}))
        return base64.b64decode(reply.data.get("value", ""), validate=True) if reply else b""

    await start(SEED)
    seller = await start(SELLER)
    buyer = await start(BUYER)
    assert await image(seller, local=True) == png, "seller cannot read the published image"
    while True:
        peers = await request(buyer, "get_providers", key=listing)
        if peers and any(peer.address == SELLER for peer in peers.nodes):
            break
        await asyncio.sleep(0.2)
    assert not await image(buyer, local=True) and not proxy.offsets
    oversized = key.replace(f":{len(png)}:", ":2097153:") + ":" + "0" * 64
    reply = await request(buyer, "get", key=oversized)
    assert not (reply and reply.data.get("value")) and not proxy.offsets
    print("PASS over 2 MiB refused before transfer", flush=True)
    for fault in ("unknown", "corrupt", "disconnect"):
        proxy.fault = fault
        assert not await image(buyer), f"{fault} exposed bytes"
        assert proxy.fault is None, f"{fault} never ran"
        print("PASS", fault, flush=True)
    processes[1].kill()
    processes[1].wait()
    seller[1].close()
    assert not await image(buyer), "offline seller returned bytes"
    seller = await start(SELLER)
    assert await image(seller, local=True) == png
    proxy.offsets.clear()
    for _ in range(2):
        assert await image(buyer) == png, "image differs from original"
    offsets = list(range(0, len(png), BLOCK))
    assert proxy.offsets == offsets * 2, proxy.offsets
    assert await request(buyer, "ping") and await request(seller, "ping")
    assert processes[0].poll() is None
    assert not proxy.errors, proxy.errors
    print(f"PASS seller restart and repeat, {len(png)} bytes, {len(offsets)} chunks")


class Proxy:
    """Restrict SOCKS CONNECT to the three test identities, with no DNS lookup."""
    def __init__(self):
        self.offsets, self.errors, self.fault = [], [], None

    async def relay(self, reader, writer):
        streams = [(reader, writer)]
        try:
            assert await reader.readexactly(3) == b"\x05\x01\x00"
            writer.write(b"\x05\x00")
            assert await reader.readexactly(4) == b"\x05\x01\x00\x03"
            size = (await reader.readexactly(1))[0]
            host = (await reader.readexactly(size)).decode("ascii")
            port = int.from_bytes(await reader.readexactly(2), "big")
            if PORTS.get(host) != port:
                raise ValueError(f"unexpected endpoint {host!r}, port {port}")
            streams.append(await asyncio.open_connection(LOOPBACK, PORTS[host]))
            writer.write(b"\x05\0\0\x01\x7f\0\0\x01\0\0")
            tasks = [asyncio.create_task(self.pipe(source, target))
                     for (source, _), (_, target) in itertools.permutations(streams)]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                task.result()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        except Exception as error:
            self.errors.append(repr(error))
        finally:
            for _, stream in streams:
                stream.close()

    async def pipe(self, reader, writer):
        while True:
            length = int.from_bytes(await reader.readexactly(4), "big")
            assert 58 < length <= 3 * 1024 * 1024
            frame = await reader.readexactly(length)
            msg = DhtMessage.FromString(frame[58:])
            if msg.query.query == "get_image":
                assert frame[:56] == BUYER[:56].encode()
                self.offsets.append(int(msg.query.args["offset"]))
                if self.fault == "unknown":
                    self.fault = None
                    msg.query.query = "unknown_to_peer"
                    frame = frame[:58] + msg.SerializeToString()
            if msg.HasField("response") and "value" in msg.response.response.data:
                assert frame[:56] == SELLER[:56].encode()
                data = msg.response.response.data
                if self.fault == "corrupt":
                    self.fault = None
                    raw = base64.b64decode(data["value"], validate=True)
                    data["value"] = base64.b64encode(raw[:-1] + bytes([raw[-1] ^ 1])).decode()
                    frame = frame[:58] + msg.SerializeToString()
                if self.fault == "disconnect" and self.offsets[-1] == BLOCK:
                    self.fault = None
                    writer.write(struct.pack("!I", len(frame)) + frame[:1024])
                    await writer.drain()
                    return
            writer.write(struct.pack("!I", len(frame)) + frame)
            await writer.drain()


def prepare(root):
    # All substitutions apply to one disposable copy. Fail on source drift.
    src = root / "src"
    shutil.copytree("src", src)

    def replace(file, pattern, value, expected=1):
        path = src / file
        result, edits = re.subn(pattern, lambda _: value, path.read_text(), flags=re.M | re.S)
        if edits != expected:
            raise RuntimeError(f"{file} changed, expected {expected} matches for {pattern!r}")
        path.write_text(result)

    config = "neroshop_config.hpp"
    replace(config, r'return "/home/" .*?"/\.config/neroshop";', 'return ".";')
    for network in ("TOR", "I2P", "RETICULUM"):
        name = "BOOTSTRAP_" + network + "_NODES"
        peers = f'{{"{SEED}", {PORTS[SEED]}}}' if network == "TOR" else ""
        replace(config, name + r" = \{.*?^\};", name + " = {" + peers + "};")
    replace("daemon/main.cpp", r'NEROSHOP_IPC_DEFAULT_PORT\);',
            'std::stoi(std::getenv("TEST_IPC")));')
    replace("core/network/tor_manager.cpp", r"void TorManager::start_tor\(\) \{.*?^\}",
            'void TorManager::start_tor() { external_tor = true; onion_address = std::getenv("TEST_HOST"); }')
    replace("core/network/socks5_client.cpp", r"^    this->port_ = reserve_available_port\(TOR_HIDDEN_SERVICE_PORT\);",
            '    this->port_ = std::stoi(std::getenv("TEST_PORT"));')
    # The fixture is already in the seller's cache. No signed record can pass.
    node = "core/protocol/p2p/node.cpp"
    replace(node, r"#include <utils/monero_utils.h>.*?#pragma GCC diagnostic pop", "")
    order_seal = (src / "core/market/order_seal.cpp").is_file()
    replace(node, r"auto network_type = monero_network_type::STAGENET;.*?^\}",
            "return false;\n}", expected=2 if order_seal else 1)
    return order_seal


def build(root):
    order_seal = prepare(root)
    pb = root / "build/pb"
    pb.mkdir(parents=True)
    subprocess.run(["protoc", "-Iproto", f"--cpp_out={pb}", f"--python_out={pb}",
                    "proto/message.proto"], check=True)
    sources = """
        crypto/sha3 database/database database/sqlite3/sqlite3
        network/sam_client network/socks5_client network/tor_manager
        protocol/p2p/file_piece_hasher protocol/p2p/key_mapper protocol/p2p/node
        protocol/p2p/routing_table protocol/rpc/json_rpc protocol/rpc/protobuf
        protocol/transport/client protocol/transport/server tools/base64 tools/timestamp
    """.split()
    if order_seal:
        sources.extend(["market/order_seal", "crypto/rsa"])
    subprocess.run([
        "g++", "-std=c++17", "-pthread", "-O0", "-DNEROSHOP_USE_PROTOBUF",
        "-DNEROSHOP_USE_SYSTEM_SOCKETS", "-include", "random", "-include", "unordered_map",
        "-Iexternal/subprocess.h", "-Iexternal/cxxopts/include", "-Iexternal/json/single_include",
        "-Iexternal/fmt/include", "external/fmt/src/format.cc", "-I" + str(root / "src"),
        root / "src/daemon/main.cpp", pb / "message.pb.cc",
        *(root / "src/core" / (name + ".cpp") for name in sources),
        "-lprotobuf", "-lcrypto", "-lsqlite3", "-o", root / "neroshopd"
    ], check=True)
    sys.path.insert(0, str(pb))


async def test(root):
    processes, proxy = [], Proxy()
    try:
        async with await asyncio.start_server(proxy.relay, LOOPBACK, 9052):
            await asyncio.wait_for(exercise(root, processes, proxy), 120)
    except BaseException:
        print("Image offsets", proxy.offsets, "proxy errors", proxy.errors, file=sys.stderr)
        for path in root.glob("*/output.log"):
            for line in path.read_text(errors="replace").splitlines():
                if re.search("error|failed|terminate|exception", line, re.I):
                    print(path.parent.name, line, file=sys.stderr)
        raise
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
            process.wait()


if __name__ == "__main__":
    if not __debug__ or os.getpid() != 1 or socket.if_nameindex() != [(1, "lo")]:
        sys.exit("Use cloud/run.sh to create a loopback-only namespace")
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
        from message_pb2 import DhtMessage
        asyncio.run(test(Path(tmp)))
