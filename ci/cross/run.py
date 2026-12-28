"""Endpoint entry point. Run only on disposable, isolated CI guests."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import sys

import chain
import rpc
from payments import native
from peer import Peer
from results import Evidence, Observation, PAIRS, SIDES, SINGLES, check
from trade import Rendezvous, Trade
from window import Window, WIN


def run(case, side, root):
    pair = case in PAIRS
    shared = root / "bus"
    funded = case == "native"
    seed = ""
    if funded and side == "linux":
        seed = sys.stdin.buffer.readline(512).decode("utf8", errors="replace").strip()
        sys.stdin.close()
    ev = Evidence(root / "evidence", case, side)
    w = Window(side, ev)
    bridge = None
    try:
        with ev.step("isolation") as row:
            if WIN:
                check(side == "windows" and os.environ.get("CROSS_FIREWALL") == "active"
                      and Path.cwd().samefile(root / "work"), "Windows firewall wrapper required")
                row["scope"] = "verified per-executable Windows firewall rules"
            else:
                chain._check_isolation()
                check(side == "linux" or case.startswith("wine-"), "Wrong guest")
                row["scope"] = "loopback only"
        w.prepare(root / side, root / ("driver-" + side))
        with ExitStack() as stack:
            sync = Rendezvous(shared, side)
            if funded:
                with ev.step("stagenet") as row:
                    wallet_link = stack.enter_context(rpc.adapter(shared, side == "linux", row, save=ev.save))
            w.configure(pair, funded)
            bridge = Peer(w.cfg, shared, side)
            bridge.start()
            if pair:
                sync.exchange("socks")
            w.account()
            if pair:
                trial = Trade(w, bridge, sync, "linux")
                with ev.step("link", w.shot) as row:
                    sync.exchange("login")
                    row["traffic"] = trial.link()
                    sync.exchange("linked")
                if funded:
                    native(w, bridge, sync, stack, seed, wallet_link)
                else:
                    trial.market(False)
                    trial.outage()
                sync.exchange("done", seconds=480)
            check(not bridge.stats()["error"], "Transport error")
            if not funded:
                ev.data["final_exit"] = w.close()
        ev.rows["environment"].update(status="pass", reason="Session completed")
    except Exception as exc:
        ev.data["aborted"] = type(exc).__name__
        if isinstance(exc, chain.Rejected) and funded:
            ev.rows["stagenet"].update(status="fail", reason=str(exc))
        if not any(v["status"] == "fail" for v in ev.rows.values()):
            ev.rows["environment"].update(status="fail", reason=str(exc) if isinstance(exc, Observation) else type(exc).__name__)
        if pair:
            (shared / ("abort-" + side)).touch()
        ev.save()
        return 1
    finally:
        try:
            w.cleanup()
        finally:
            if bridge:
                ev.data["traffic"] = bridge.stats()
                ev.data["frames"] = bridge.frames
                ev.data["daemon_log"] = w.daemon_log()
                bridge.stop()
            ev.save()
    return int(any(row["status"] == "fail" for row in ev.rows.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("case", choices=SINGLES + PAIRS)
    p.add_argument("side", choices=SIDES)
    p.add_argument("root", type=Path)
    args = p.parse_args()
    sys.exit(run(args.case, args.side, args.root.resolve()))
