"""Endpoint entry point. Run only on disposable, isolated CI guests."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import sys

import chain
import rpc
from peer import Peer
from results import Evidence, PAIRS, SIDES, SINGLES, check
from trade import Rendezvous, Trade
from window import Window, WIN


def run(case, side, root):
    pair = case in PAIRS
    shared = root / "bus"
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
            live = False
            binary = Path("/usr/bin/monerod")
            sync = Rendezvous(shared, side)
            if pair:
                linux = side == "linux"
                if linux and binary.is_file():
                    try:
                        with ev.step("genesis") as row:
                            stack.enter_context(chain.genesis(binary))
                            stack.enter_context(rpc.adapter(shared, True))
                            live = True
                            row["height"] = 1
                    except chain.Rejected as exc:
                        ev.rows["genesis"]["reason"] = str(exc)
                        ev.save()
                elif linux:
                    ev.skip("genesis", "No distribution monerod in this guest")
                remote = sync.exchange("node", live)
                if not linux:
                    if remote is True:
                        with ev.step("genesis") as row:
                            stack.enter_context(rpc.adapter(shared, False))
                            live = True
                            row["height"] = 1
                    else:
                        ev.skip("genesis", "No checked RPC on the Linux side")
            w.configure(pair, live)
            bridge = Peer(w.cfg, shared, side)
            bridge.start()
            if pair:
                sync.exchange("socks")
            w.account()
            if pair:
                Trade(w, bridge, sync, case.split("-")[1]).run(live, stack)
            check(not bridge.stats()["error"], "Transport error")
            ev.data["final_exit"] = w.close()
        ev.rows["environment"].update(status="pass", reason="Session completed")
    except Exception as exc:
        ev.data["aborted"] = type(exc).__name__
        if isinstance(exc, chain.Rejected) and pair and ev.rows["genesis"]["status"] == "pass":
            ev.rows["genesis"].update(status="fail", reason=str(exc))
        if not any(v["status"] == "fail" for v in ev.rows.values()):
            ev.rows["environment"].update(status="fail", reason=type(exc).__name__)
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
