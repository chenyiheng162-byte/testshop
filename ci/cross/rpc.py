"""Read-only wallet synchronization through the same private job directory.

Only the Linux guest starts monerod. The second guest exposes a loopback
adapter with no configurable destination. Pass successful responses verbatim.
"""
from contextlib import contextmanager
import http.client
import http.server
import json
import re
import secrets
import socketserver
import threading
import time

from chain import HOST, RPC, check_info, Rejected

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
    "get_rpc_version", "get_output_blacklist",
))
REQUEST_LIMIT = 2 << 20
RESPONSE_LIMIT = 8 << 20


def allow(path, body):
    if len(body) > REQUEST_LIMIT:
        return False
    if path in PATHS:
        return True
    if path != "/json_rpc":
        return False
    def unique(fields):
        obj = dict(fields)
        if len(obj) != len(fields):
            raise ValueError("Duplicate RPC field")
        return obj

    try:
        obj = json.loads(body, object_pairs_hook=unique)
        return isinstance(obj, dict) and obj.get("method") in METHODS
    except (ValueError, TypeError, RecursionError):
        return False


def query(path, body):
    if not allow(path, body):
        raise Rejected("Unsupported wallet RPC")
    conn = http.client.HTTPConnection(HOST, RPC, timeout=5)
    try:
        conn.request("POST", path, body, {"Content-Type": content_type(path)})
        response = conn.getresponse()
        data = response.read(RESPONSE_LIMIT + 1)
        if response.status != 200 or len(data) > RESPONSE_LIMIT:
            raise Rejected("Unexpected private RPC reply")
        if path in ("/get_info", "/getinfo"):
            check_info(response.status, data)
        return data
    finally:
        conn.close()


def content_type(path):
    return "application/octet-stream" if path.endswith(".bin") else "application/json"


def write(target, packet):
    tmp = target.with_suffix(".part")
    with tmp.open("xb") as out:
        out.write(packet)
    tmp.rename(target)


def process(request):
    if not re.fullmatch(r"[0-9a-f]{32}\.req", request.name) or request.is_symlink():
        raise Rejected("Unexpected request file")
    try:
        with request.open("rb") as src:
            path = src.readline(90).rstrip(b"\n").decode("ascii")
            reply = query(path, src.read(REQUEST_LIMIT + 1))
    except (Rejected, ValueError, OSError, http.client.HTTPException):
        reply = b""
    request.unlink()
    write(request.with_suffix(".res"), reply)


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *_):
        pass

    def do_POST(self):
        data = b""
        try:
            n = int(self.headers.get("Content-Length", "-1"))
            if 0 <= n <= REQUEST_LIMIT and "Transfer-Encoding" not in self.headers:
                body = self.rfile.read(n)
                if len(body) == n and allow(self.path, body):
                    key = secrets.token_hex(16)
                    file = self.server.folder / (key + ".req")
                    write(file, self.path.encode("ascii") + b"\n" + body)
                    answer = file.with_suffix(".res")
                    deadline = time.monotonic() + 6
                    while not answer.is_file() and time.monotonic() < deadline:
                        time.sleep(.025)
                    if answer.is_file() and not answer.is_symlink() and answer.stat().st_size <= RESPONSE_LIMIT:
                        data = answer.read_bytes()
                        answer.unlink()
        except (OSError, ValueError):
            pass
        self.send_response(200 if data else 503)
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
def adapter(folder, linux):
    stopped = threading.Event()
    errors = []
    if linux:
        def work():
            try:
                while not stopped.wait(.025):
                    for request in folder.glob("*.req"):
                        process(request)
            except Exception:
                errors.append("Wallet RPC adapter failed")
    else:
        server = Server((HOST, RPC), Handler)
        server.folder = folder
        work = server.serve_forever
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    try:
        if not linux:
            query("/get_info", b"{}")
        yield
    finally:
        stopped.set()
        if not linux:
            server.shutdown()
            server.server_close()
        thread.join(7)
    if errors or thread.is_alive():
        raise Rejected("Wallet RPC adapter stopped unexpectedly")
