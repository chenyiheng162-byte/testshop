"""A read-only beta stagenet compatibility probe. Never fund wallets here."""

import argparse
from contextlib import contextmanager, ExitStack
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time


RPC = 38081
HOST = "127.0.0.1"
MAX_BODY = 65536
# See tests/escrow/real_flow_test.cpp. This is a lower bound, not a recipe.
COINBASE_MATURITY = 60


class Rejected(Exception):
    """Only fixed, non-sensitive diagnostics may be exposed to CI."""


def check_info(status, body):
    """Check the beta /get_info contract plus private genesis invariants."""
    if status != 200 or len(body) > MAX_BODY:
        raise Rejected("Unexpected HTTP status or response size")
    data = json.loads(body)
    if not (isinstance(data, dict) and data.get("status") == "OK"
            and data.get("nettype") == "stagenet" and data.get("stagenet") is True
            and data.get("mainnet") is False and data.get("testnet") is False):
        raise Rejected("Missing or conflicting stagenet identity")
    if not (data.get("offline") is True and data.get("untrusted") is False
            and data.get("was_bootstrap_ever_used") is False
            and data.get("bootstrap_daemon_address") == ""):
        raise Rejected("Offline mode without an upstream daemon is required")
    for field, value in (("height", 1), ("incoming_connections_count", 0),
                         ("outgoing_connections_count", 0)):
        if type(data.get(field)) is not int or data[field] != value:
            raise Rejected("Expected only genesis and no peers")


def _private_stack():
    if Path("/.dockerenv").is_file():
        return True
    # WSL may deny a non-root user access to PID 1's namespace. The privileged
    # launcher compares it before setuid and passes the new namespace inode.
    proof = os.environ.get("CROSS_UNSHARED_NETNS")
    if proof:
        return proof == os.readlink("/proc/self/ns/net")
    return not os.path.samefile("/proc/self/ns/net", "/proc/1/ns/net")


def _check_isolation():
    if (sys.platform != "linux" or os.geteuid() == 0
            or {name for _, name in socket.if_nameindex()} != {"lo"}
            or not _private_stack()):
        raise Rejected("Run unprivileged in a fresh Linux network namespace with only lo")


def _owns_rpc(pid):
    # Never connect to a pre-existing daemon on the same port.
    for row in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        columns = row.split()
        if columns[1] == f"0100007F:{RPC:04X}" and columns[3] == "0A":
            for fd in Path(f"/proc/{pid}/fd").iterdir():
                try:
                    if os.readlink(fd) == f"socket:[{columns[9]}]":
                        return True
                except FileNotFoundError:
                    continue
            raise Rejected("Unexpected RPC listener")
    return False


def _verify(daemon):
    if daemon.poll() is not None:
        raise Rejected(f"monerod exited ({daemon.returncode})")
    if not _owns_rpc(daemon.pid):
        raise Rejected("Missing RPC listener")
    rpc = http.client.HTTPConnection(HOST, RPC, timeout=4)
    try:
        rpc.request("POST", "/get_info", b"{}", {"Content-Type": "application/json"})
        response = rpc.getresponse()
        check_info(response.status, response.read(MAX_BODY + 1))
    finally:
        rpc.close()


def _stop(daemon):
    daemon.terminate()
    try:
        daemon.wait(timeout=5)
    except subprocess.TimeoutExpired:
        daemon.kill()
        daemon.wait(timeout=5)


def _start(binary, stack):
    _check_isolation()
    binary = Path(binary).resolve(strict=True)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise Rejected("Expected an executable monerod")
    work = stack.enter_context(tempfile.TemporaryDirectory(dir=Path.cwd()))
    config = Path(work) / "empty.conf"
    config.touch(mode=0o600)
    args = ["/usr/bin/taskset", "-c", str(min(os.sched_getaffinity(0))), str(binary),
            "--config-file", str(config), "--data-dir", work,
            "--stagenet", "--offline", "--fixed-difficulty", "1",
            "--no-igd", "--no-zmq", "--non-interactive", "--max-concurrency", "1",
            "--check-updates", "disabled", "--rpc-ssl", "disabled", "--restricted-rpc",
            "--p2p-bind-ip", HOST, "--p2p-bind-port", "38080",
            "--rpc-bind-ip", HOST, "--rpc-bind-port", str(RPC)]
    daemon = subprocess.Popen(args, cwd=work, env={"HOME": work, "TMPDIR": work},
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    stack.callback(_stop, daemon)
    deadline = time.monotonic() + 20
    while not _owns_rpc(daemon.pid):
        if daemon.poll() is not None:
            raise Rejected(f"monerod exited during startup ({daemon.returncode})")
        if time.monotonic() >= deadline:
            raise Rejected("Timed out waiting for private RPC")
        time.sleep(0.2)
    _verify(daemon)
    return daemon


_PROBE_ERRORS = (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError)


@contextmanager
def genesis(binary):
    """Keep a restricted, genesis-only daemon alive for an isolated GUI test."""
    with ExitStack() as stack:
        try:
            daemon = _start(binary, stack)
        except _PROBE_ERRORS as exc:
            raise Rejected(type(exc).__name__) from None
        yield f"http://{HOST}:{RPC}"
        try:
            _verify(daemon)
        except _PROBE_ERRORS as exc:
            raise Rejected(type(exc).__name__) from None


def preflight(monerod=None):
    result = {
        "status": "not_run",
        "reason": "Fresh rewards need at least 60 blocks to mature, beyond the few-block limit",
        "coinbase_maturity": COINBASE_MATURITY,
        "blocks_generated": 0,
        "probe": {"status": "not_run", "reason": "No private monerod supplied"},
    }
    if monerod is not None:
        try:
            with genesis(monerod):
                pass
        except (Rejected, *_PROBE_ERRORS) as exc:
            detail = str(exc) if isinstance(exc, Rejected) else type(exc).__name__
            result["probe"] = {"status": "fail", "reason": detail}
        else:
            result["probe"] = {"status": "pass", "reason": "Isolated genesis RPC only"}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monerod", type=Path, help="Optional trusted local binary in a Linux netns")
    report = preflight(parser.parse_args().monerod)
    print(json.dumps(report, sort_keys=True))
    sys.exit(int(report["probe"]["status"] == "fail"))
