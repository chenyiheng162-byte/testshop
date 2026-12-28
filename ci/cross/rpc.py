"""Wallet RPC only. Both clients see loopback, only the Windows relay dials out."""
from contextlib import closing, contextmanager
import hashlib
import http.client
import http.server
import ipaddress
import json
import os
import queue
import re
import secrets
import socket
import socketserver
import sys
import threading
import time

from chain import HOST, RPC, check_info, decode, Rejected


# Resolve before the Windows DNS block. Neither peer frames, HTTP headers nor
# wallet requests can select the upstream, protocol, address or port.
NODES = {
    "node.monerodevs.org": 38089,
    "node2.monerodevs.org": 38089,
    "stagenet.xmr-tw.org": 38081,
}
BROADCAST = ("/sendrawtransaction", "/send_raw_transaction")
PATHS = frozenset((
    "/get_info", "/getinfo", "/get_height", "/getheight", "/get_version",
    "/get_blocks.bin", "/getblocks.bin", "/getblocks_by_height.bin", "/get_hashes.bin",
    "/gethashes.bin", "/get_o_indexes.bin", "/gettransactions", "/get_transactions",
    "/get_transaction_pool_hashes.bin", "/get_transaction_pool_hashes",
    "/get_transaction_pool", "/get_outs.bin", "/get_outs", "/get_output_distribution.bin",
    "/get_limit", "/get_height.bin", "/get_fee_estimate", "/getblocksbyheight.bin",
    "/getblocks_by_height", "/get_transaction_pool_stats", "/is_key_image_spent",
))
METHODS = frozenset((
    "get_version", "get_info", "get_block_count", "getblockcount", "get_height",
    "get_last_block_header", "get_block_header_by_height", "get_block_headers_range",
    "get_block_header_by_hash", "get_block", "get_fee_estimate", "hard_fork_info",
    "get_output_histogram", "get_output_distribution", "get_transaction_pool_backlog",
    "get_rpc_version", "get_output_blacklist", "get_txpool_backlog",
))
REQUEST_LIMIT = 2 << 20
RESPONSE_LIMIT = 32 << 20
# A fresh wallet downloads the whole chain and public nodes can take most of a minute.
WAIT = 90
ERRORS = (Rejected, ValueError, OSError, http.client.HTTPException)


def public(ip):
    addr = ipaddress.IPv4Address(ip)
    return addr.is_global and not addr.is_multicast and str(addr) == ip


def resolve():
    pins = {}
    for host, port in NODES.items():
        try:
            ips = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        except OSError:
            continue
        for _, _, _, _, (ip, _) in ips:
            if public(ip):
                pins[host] = ip
                break
    if not pins:
        raise Rejected("No public stagenet IPv4 address resolved")
    return pins


def allow(path, body):
    if len(body) > REQUEST_LIMIT:
        return False
    if path in PATHS:
        return True
    try:
        if path == "/json_rpc":
            return decode(body).get("method") in METHODS
        if path in BROADCAST:
            obj = decode(body)
            blob = obj.get("tx_as_hex")
            return (isinstance(blob, str) and len(blob) % 2 == 0
                    and re.fullmatch("[0-9a-fA-F]+", blob) is not None
                    and obj.get("do_not_relay", False) is False
                    and set(obj) <= {"tx_as_hex", "do_not_relay", "do_sanity_checks", "client"})
    except (Rejected, TypeError):
        pass
    return False


def content_type(path):
    return "application/octet-stream" if path.endswith(".bin") else "application/json"


def request(conn, path, body, host=None):
    headers = {"Content-Type": content_type(path)}
    if host:
        headers["Host"] = host
    conn.request("POST", path, body, headers)
    response = conn.getresponse()
    data = response.read(RESPONSE_LIMIT + 1)
    if response.status != 200 or len(data) > RESPONSE_LIMIT:
        raise Rejected("Unexpected wallet RPC reply")
    if path in ("/get_info", "/getinfo"):
        check_info(response.status, data)
    if path == "/json_rpc" and decode(body)["method"] == "get_info":
        check_info(response.status, data, wrapped=True)
    return data


class Unavailable(Rejected):
    """The loopback adapter failed to return a usable HTTP response."""


def query(path, body, timeout=5):
    """Local callers never bypass the same policy as the packaged wallets."""
    if not allow(path, body):
        raise Rejected("Unsupported wallet RPC")
    try:
        with closing(http.client.HTTPConnection(HOST, RPC, timeout=timeout)) as conn:
            return request(conn, path, body)
    except ERRORS:
        raise Unavailable("Local stagenet RPC failed") from None


def height():
    return check_info(200, query("/get_info", b"{}", timeout=25))


def transaction(txid, details=False):
    if not isinstance(txid, str) or not re.fullmatch("[a-fA-F0-9]{64}", txid):
        raise Rejected("Invalid transaction hash")
    body = json.dumps({"txs_hashes": [txid], "decode_as_json": details}).encode()
    result = decode(query("/get_transactions", body, timeout=25))
    if result.get("status") != "OK":
        raise Rejected("Transaction lookup failed")
    rows = result.get("txs", [])
    if rows == [] and result.get("missed_tx") == [txid]:
        return None
    if not (isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
            and rows[0].get("tx_hash") == txid):
        raise Rejected("Missing, duplicate or mismatched transaction")
    tx = rows[0]
    if tx.get("in_pool") is True:
        return None
    if tx.get("in_pool") is not False or type(tx.get("block_height")) is not int or tx["block_height"] <= 0:
        raise Rejected("No verified block height")
    return tx


def confirmations(txid):
    tx = transaction(txid)
    return max(0, height() - tx["block_height"]) if tx else 0


def fee(txid):
    tx = transaction(txid, details=True)
    if not tx or not isinstance(tx.get("as_json"), str):
        raise Rejected("Missing confirmed transaction details")
    rct = decode(tx["as_json"]).get("rct_signatures")
    if not isinstance(rct, dict) or type(rct.get("txnFee")) is not int or rct["txnFee"] <= 0:
        raise Rejected("Missing transaction fee")
    return rct["txnFee"]


# monerod allows three RPC connections per public address by default.
CONNECTIONS = 2


class Upstream:
    def __init__(self, row, save):
        self.connections = row["connections"] = []
        self.broadcasts = row["broadcasts"] = {"linux": [], "windows": []}
        # path: [calls, failures, reply bytes, seconds, slowest]
        self.stats = row["rpc"] = {}
        pins = decode(os.environ.pop("CROSS_RPC_PINS", "{}"))
        if set(pins) - set(NODES):
            raise Rejected("Unknown stagenet host")
        self.nodes = [(name, (pins[name], port)) for name, port in NODES.items() if name in pins]
        if not all(public(ip) for _, (ip, _) in self.nodes):
            raise Rejected("Invalid public stagenet address")
        # Callers queue for one of these kept-alive connections.
        self.slots = queue.LifoQueue()
        for _ in range(CONNECTIONS):
            self.slots.put((None, None))
        self.current = 0
        try:
            self.post("/get_info", b"{}", timeout=6)
        except ERRORS:
            raise Rejected("No synchronized stagenet RPC available") from None
        finally:
            save()
        row["selected"] = self.nodes[self.current][0]

    def post(self, path, body, source="windows", timeout=18):
        if not allow(path, body) or not self.nodes:
            raise Rejected("Unsupported wallet RPC")
        try:
            index, conn = self.slots.get(timeout=WAIT)
        except queue.Empty:
            raise Rejected("Stagenet RPC queue is full") from None
        try:
            failure = None
            for _ in range(len(self.nodes) + 1):
                current = self.current
                name, address = self.nodes[current]
                # Never send a broadcast on a connection that may have gone stale.
                reused = conn is not None and index == current and path not in BROADCAST
                sent = False
                try:
                    if not reused:
                        if conn is not None:
                            conn.close()
                        index, conn = current, http.client.HTTPConnection(*address, timeout=timeout)
                        conn.connect()
                    elif conn.sock is None:
                        conn.connect()
                    conn.timeout = timeout
                    conn.sock.settimeout(timeout)
                    ip, port = conn.sock.getpeername()
                    peer = dict(host=name, ip=ip, port=port)
                    if peer not in self.connections:
                        self.connections.append(peer)
                    if (ip, port) != address:
                        raise Rejected("Stagenet peer mismatch")
                    if path in BROADCAST:
                        blob = bytes.fromhex(decode(body)["tx_as_hex"])
                        self.broadcasts[source].append(hashlib.sha256(blob).hexdigest())
                    sent = True
                    entry = self.stats.setdefault(source + " " + path, [0, 0, 0, 0.0, 0.0])
                    entry[0] += 1
                    began = time.monotonic()
                    try:
                        data = request(conn, path, body, f"{name}:{address[1]}")
                        entry[2] += len(data)
                        return data
                    except ERRORS:
                        entry[1] += 1
                        raise
                    finally:
                        spent = time.monotonic() - began
                        entry[3] = round(entry[3] + spent, 1)
                        entry[4] = round(max(entry[4], spent), 1)
                except ERRORS as exc:
                    failure = exc
                    if conn is not None:
                        conn.close()
                    conn = None
                    # Never replay a broadcast, even if only the response was lost.
                    if sent and path in BROADCAST:
                        raise
                    # A stale connection gets a fresh one; a refusal moves on.
                    if not reused and self.current == current:
                        self.current = (current + 1) % len(self.nodes)
            raise failure
        finally:
            self.slots.put((index, conn))


def write(target, packet):
    tmp = target.with_suffix(".part")
    with tmp.open("xb") as out:
        out.write(packet)
    tmp.rename(target)


def process(request_file, relay=query):
    if not re.fullmatch(r"[0-9a-f]{32}\.req", request_file.name) or request_file.is_symlink():
        raise Rejected("Unexpected request file")
    try:
        with request_file.open("rb") as src:
            path = src.readline(90).rstrip(b"\n").decode("ascii")
            reply = relay(path, src.read(REQUEST_LIMIT + 1))
    except ERRORS:
        reply = b""
    request_file.unlink()
    write(request_file.with_suffix(".res"), reply)


def via_bus(folder, path, body):
    file = folder / (secrets.token_hex(16) + ".req")
    write(file, path.encode("ascii") + b"\n" + body)
    answer = file.with_suffix(".res")
    deadline = time.monotonic() + WAIT
    while not answer.is_file() and time.monotonic() < deadline:
        time.sleep(.025)
    if answer.is_file() and not answer.is_symlink() and answer.stat().st_size <= RESPONSE_LIMIT:
        data = answer.read_bytes()
        answer.unlink()
        return data
    raise Rejected("No wallet RPC response on private bus")


class WalletLink:
    """Pause new requests on the local wallet listener during the one outage."""
    def __init__(self, relay):
        self.relay = relay
        self.blocked = threading.Event()
        self.dropped = threading.Event()
        self.recovered = threading.Event()
        self.broadcast_blocked = threading.Event()

    def __call__(self, path, body):
        if self.blocked.is_set():
            if path in BROADCAST:
                self.broadcast_blocked.set()
            self.dropped.set()
            raise Rejected("Wallet link offline")
        resuming = self.dropped.is_set()
        data = self.relay(path, body)
        if data and resuming and not self.blocked.is_set():
            self.recovered.set()
        return data


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 30
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_POST(self):
        data = b""
        try:
            n = int(self.headers.get("Content-Length", "-1"))
            if (0 <= n <= REQUEST_LIMIT and "Transfer-Encoding" not in self.headers
                    and len(self.headers.get_all("Content-Length")) == 1):
                body = self.rfile.read(n)
                if len(body) == n and allow(self.path, body):
                    data = self.server.relay(self.path, body)
        except ERRORS:
            pass
        self.send_response(200 if data else 503)
        if not data:
            self.send_header("Connection", "close")
        self.send_header("Content-Type", content_type(self.path))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Server(socketserver.ThreadingTCPServer):
    # TCPServer avoids HTTPServer's reverse lookup on bind.
    daemon_threads = True

    def handle_error(self, *_):
        pass


@contextmanager
def adapter(folder, linux, row, save=lambda: None):
    ready = folder / "rpc.ready"
    stopped = threading.Event()
    errors = []
    with Server((HOST, RPC), Handler) as server:
        if linux:
            deadline = time.monotonic() + 120
            while not ready.is_file():
                if (folder / "abort-windows").exists() or time.monotonic() > deadline:
                    raise Rejected("Windows wallet RPC relay not ready")
                time.sleep(.25)
            server.relay = lambda path, body: via_bus(folder, path, body)
        else:
            if os.name != "nt" or os.environ.get("CROSS_FIREWALL") != "active":
                raise Rejected("Windows firewall required for public stagenet relay")
            upstream = Upstream(row, save)
            server.relay = upstream.post

            def forward(item, busy):
                try:
                    process(item, lambda path, body: upstream.post(path, body, "linux"))
                except Exception:
                    errors.append("Wallet RPC bridge stopped unexpectedly")
                finally:
                    busy.discard(item)

            def work():
                # One slow reply must not hold back the other wallet's requests.
                busy = set()
                try:
                    while not stopped.wait(.025):
                        for item in folder.glob("*.req"):
                            if item not in busy and item.exists():
                                busy.add(item)
                                threading.Thread(target=forward, args=(item, busy), daemon=True).start()
                except Exception:
                    errors.append("Wallet RPC bridge stopped unexpectedly")

            bridge = threading.Thread(target=work, daemon=True)
            bridge.start()
        server.relay = WalletLink(server.relay)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            row["height"] = height()
            save()
            if not linux:
                ready.touch(exist_ok=False)
            yield server.relay
        finally:
            stopped.set()
            server.shutdown()
            thread.join(5)
            if not linux:
                bridge.join(22)
                ready.unlink(missing_ok=True)
            save()
        if errors or thread.is_alive() or (not linux and bridge.is_alive()):
            raise Rejected("Wallet RPC adapter stopped unexpectedly")


if __name__ == "__main__":
    if sys.argv[1:] != ["--resolve"]:
        raise SystemExit("Expected --resolve")
    print(json.dumps(resolve()))
