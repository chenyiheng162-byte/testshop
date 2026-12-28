"""One bounded stagenet distribution from a disposable WSL wallet RPC."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import urllib.request

import chain
import rpc
from results import check
from window import wait

RESTORE_HEIGHT = 2280000
PRICE = 10_000_000_000
FEE_LIMIT = 5_000_000_000
OUTPUT = PRICE + FEE_LIMIT
REQUIRED = 4 * OUTPUT + FEE_LIMIT
MISSING = "STAGENET_SEED_1 unavailable"
SHORT = "Need 0.065 unlocked sXMR in account 0 since height 2280000"
PORT = 38083
URL = f"http://127.0.0.1:{PORT}/json_rpc"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def owns_port(process):
    check(process.poll() is None, "Funding wallet RPC exited")
    for line in Path("/proc/net/tcp").read_text().splitlines()[1:]:
        fields = line.split()
        if fields[1] == f"0100007F:{PORT:04X}" and fields[3] == "0A":
            for fd in Path(f"/proc/{process.pid}/fd").iterdir():
                try:
                    if os.readlink(fd) == "socket:[" + fields[9] + "]":
                        return True
                except FileNotFoundError:
                    continue
            check(False, "Unexpected wallet RPC listener")
    return False


@contextmanager
def donor():
    chain._check_isolation()
    with tempfile.TemporaryDirectory(dir=Path.home()) as scratch:
        password = secrets.token_hex(32)
        config = Path(scratch) / "wallet.conf"
        config.write_text("rpc-login=beta:" + password + "\n")
        command = [
            "/usr/bin/monero-wallet-rpc", "--config-file", str(config), "--stagenet",
            "--daemon-address", "127.0.0.1:38081", "--untrusted-daemon", "--daemon-ssl", "disabled",
            "--rpc-bind-ip", "127.0.0.1", "--rpc-bind-port", str(PORT), "--rpc-ssl", "disabled",
            "--wallet-dir", scratch, "--log-file", "/dev/null", "--max-concurrency", "1",
        ]
        process = subprocess.Popen(command, cwd=scratch, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            auth = urllib.request.HTTPPasswordMgrWithDefaultRealm()
            auth.add_password(None, URL, "beta", password)
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                                 urllib.request.HTTPDigestAuthHandler(auth))

            def call(method, **params):
                check(owns_port(process), "Funding RPC unavailable")
                data = json.dumps(dict(jsonrpc="2.0", id="1", method=method, params=params)).encode()
                request = urllib.request.Request(URL, data, {"Content-Type": "application/json"})
                with client.open(request, timeout=300) as stream:
                    response = json.load(stream)
                check("result" in response and "error" not in response, "Funding wallet rejected " + method)
                return response["result"]

            wait(lambda: owns_port(process), "funding wallet RPC startup", 35)
            yield call
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def distribute(seed, addresses):
    if not seed:
        return {"skip": MISSING}
    check(re.fullmatch(r"[a-z]+(?: [a-z]+){24}", seed), "Expected one English 25-word stagenet seed")
    check(len(addresses) == len(set(addresses)) == 4 and
          all(re.fullmatch("5[1-9A-HJ-NP-Za-km-z]{94}", a) for a in addresses),
          "Expected four distinct stagenet buyers")
    tip = rpc.height()
    check(tip > RESTORE_HEIGHT, "Stagenet height below fixture restore point")
    with donor() as call:
        call("restore_deterministic_wallet", filename="fixture", password=secrets.token_hex(24),
             seed=seed, restore_height=RESTORE_HEIGHT)
        call("refresh")
        check(call("get_height")["height"] >= tip, "Incomplete funding wallet sync")
        available = call("get_balance", account_index=0)["unlocked_balance"]
        if available < REQUIRED:
            return {"skip": SHORT}
        # Review fee and total before a single relay. Do not repeat on uncertainty.
        tx = call("transfer", account_index=0, do_not_relay=True, get_tx_metadata=True,
                  destinations=[dict(address=a, amount=OUTPUT) for a in addresses])
        check(tx["amount"] == len(addresses) * OUTPUT and 0 < tx["fee"] <= FEE_LIMIT
              and re.fullmatch("[a-f0-9]{64}", tx["tx_hash"]), "Unsafe distribution amount, fee or hash")
        result = call("relay_tx", hex=tx["tx_metadata"])
        check(result["tx_hash"] == tx["tx_hash"], "Distribution hash disagreement")
        return dict(txid=tx["tx_hash"], fee_atomic=tx["fee"], outputs=4, each_atomic=OUTPUT)
