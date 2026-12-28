"""Expected observations are defined independently of what a job manages to write."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import time

FIRST = ("isolation", "package", "unpack", "open", "create", "seed", "register",
         "close", "reopen", "login")
FAULTS = ("partition", "restart", "kill-buyer", "kill-seller", "kill-daemon")
FUNDED = ("payment", "outcome", "order", "message", "settlement", "no-duplicate", "agreement")
SINGLES = ("ubuntu-22.04", "ubuntu-24.04", "windows-2022")
PAIRS = tuple(f"{engine}-{buyer}{suffix}" for engine in ("native", "wine") for buyer in ("linux", "windows")
              for suffix in ("", "-direct", "-arbitration"))
BLOCK = "Funding stopped: coinbase maturity exceeds the few-block budget"
SIDES = ("linux", "windows")


def matrix(case, side):
    names = list(FIRST) + ["environment"]
    if case in PAIRS:
        names += ["genesis", "link", "listing", "message", "order"]
        if case.split("-")[1] == side:
            names += ["checkout", "wallet-ready"]
        if case.endswith("-arbitration"):
            names += ["arbiter-config"]
            if side == "linux":
                names += ["arbiter-account", "arbiter-accept"]
        if not case.endswith("-direct"):
            names += ["escrow"]
        for fault in FAULTS:
            names += [f"{fault}.{part}" for part in ("action", "records", "order")]
            if not case.endswith("-direct"):
                names.append(fault + ".escrow")
    return names


def put(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf8")
    temp.replace(path)


class Evidence:
    def __init__(self, root, case, side):
        self.root = root / case / side
        self.root.mkdir(parents=True, exist_ok=True)
        self.rows = {name: {"status": "not_run", "reason": "Prerequisite not reached"}
                     for name in matrix(case, side)}
        self.data = {"case": case, "side": side, "steps": self.rows}
        self.save()

    def save(self):
        put(self.root / "result.json", self.data)

    def skip(self, name, reason):
        self.rows[name] = {"status": "not_run", "reason": reason}
        self.save()

    @contextmanager
    def step(self, name, capture=None):
        if name not in self.rows or self.rows[name]["status"] != "not_run":
            raise ValueError("Unknown or repeated step")
        start = time.monotonic()
        row = self.rows[name] = {"status": "fail", "reason": "Step interrupted"}
        self.save()
        try:
            yield row
            if capture:
                capture(name)
                row["shot"] = name + ".png"
            if "failure" in row:
                row.update(status="fail", reason=row.pop("failure"))
            else:
                row.update(status="pass", reason="Observed")
        except Exception as exc:
            # Unexpected exceptions can contain customer data, QML text or command lines.
            row["reason"] = str(exc) if isinstance(exc, Observation) else type(exc).__name__
            if capture:
                try:
                    capture(name)
                    row["shot"] = name + ".png"
                except Exception:
                    pass
            raise
        finally:
            row["seconds"] = round(time.monotonic() - start, 2)
            self.save()


class Observation(Exception):
    """Use only with constant diagnostics or safe numeric identifiers."""


def check(ok, msg):
    if not ok:
        raise Observation(msg)


def targets():
    for case in SINGLES:
        yield case, "windows" if case.startswith("windows") else "linux"
    for case in PAIRS:
        for side in SIDES:
            yield case, side


def valid_png(path):
    if path.is_symlink() or not path.is_file() or not 64 < path.stat().st_size <= 8 << 20:
        return False
    with path.open("rb") as image:
        if image.read(8) != bytes.fromhex("89504e470d0a1a0a"):
            return False
        image.seek(-8, 2)
        return image.read() == bytes.fromhex("49454e44ae426082")


def read_rows(root, case, side):
    path = root / case / side / "result.json"
    expected = matrix(case, side)
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        if data["case"] != case or data["side"] != side or set(data["steps"]) != set(expected):
            raise ValueError()
        for name, row in data["steps"].items():
            if row["status"] not in ("pass", "fail", "not_run") or not isinstance(row["reason"], str):
                raise ValueError()
            if row["status"] == "pass" and name not in ("isolation", "package", "unpack", "genesis", "environment"):
                shot = path.parent / (name + ".png")
                if row.get("shot") != shot.name or not valid_png(shot):
                    row.update(status="fail", reason="Required screenshot missing or malformed")
            if (row["status"] == "pass" and name == "seed" and row.get("visible_words") != 25):
                row.update(status="fail", reason="Missing seed count")
            if (row["status"] == "pass" and name == "package"
                    and not re.fullmatch("[a-f0-9]{64}", row.get("sha256", ""))):
                row.update(status="fail", reason="Missing verified package digest")
        return data["steps"]
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        result = {k: {"status": "not_run", "reason": "No usable job evidence"} for k in expected}
        if path.exists():
            result["evidence"] = {"status": "fail", "reason": "Malformed result"}
        return result


def aggregate(root):
    rows = []
    states = {"success": "pass", "failure": "fail", "cancelled": "not_run", "skipped": "not_run"}
    for job, info in json.loads(os.environ.get("DEPENDENCIES") or "{}").items():
        rows.append(dict(case="workflow", side="ci", step=job, status=states[info["result"]],
                         reason="Actions job " + info["result"]))
    for case in SINGLES + PAIRS:
        stage = root / (case + "-setup.txt")
        state = stage.read_text(encoding="utf8").strip() if stage.is_file() else "skipped"
        rows.append(dict(case=case, side="ci", step="prepare", status=states.get(state, "fail"),
                         reason="Download and runner preparation " + state))
        if (root / (case + "-failure.txt")).is_file():
            rows.append(dict(case=case, side="ci", step="runner", status="fail",
                             reason="See runner log for WSL, firewall or endpoint failure"))
    for case, side in targets():
        for step, record in read_rows(root, case, side).items():
            rows.append(dict(record, case=case, side=side, step=step))
    for side in SIDES:
        digests = {r["sha256"] for r in rows if r["step"] == "package"
                   and r["side"] == side and r["status"] == "pass"}
        if len(digests) > 1:
            rows.append(dict(case="workflow", side=side, step="package-consistency",
                             status="fail", reason="Different package digests across jobs"))
    for case in PAIRS:
        flows = ("direct",) if case.endswith("-direct") else (
            ("arbitration",) if case.endswith("-arbitration") else ("release", "refund"))
        rows.append(dict(case=case, side="both", step="funding", status="not_run", reason=BLOCK))
        for flow in flows:
            for check_name in FUNDED + FAULTS:
                rows.append(dict(case=case, side="both", step=flow + "." + check_name,
                                 status="not_run", reason=BLOCK))
    return rows


def summary(root):
    rows = aggregate(root)
    counts = {s: sum(row["status"] == s for row in rows) for s in ("pass", "fail", "not_run")}
    pair = json.loads(os.environ.get("PAIR") or "{}")
    report = {"counts": counts, "builds": pair, "results": rows, "blocks_generated": 0}
    put(root / "summary.json", report)
    labels = {"pass": "通过", "fail": "失败", "not_run": "没跑"}
    md = ["# Beta 验收", " · ".join(f"{labels[s]} {n}" for s, n in counts.items()), ""]
    for side, b in pair.items():
        md.append(f"* {side} run {b['run']} @ `{b['sha']}`")
    if len({b["sha"] for b in pair.values()}) > 1:
        md.append("* 两个包来自不同的提交，不能当作同一版本验收。")
    md += ["", "第二段表示买家系统。Wine 是兼容层。未出块，付款和结算未验证。",
           "", "|环境|端|检查|结果|秒|说明|截图|", "|---|---|---|---|---|---|---|"]
    for row in sorted(rows, key=lambda r: ("fail", "pass", "not_run").index(r["status"])):
        note = re.sub(r"[|\r\n<>]", " ", row["reason"])[:180]
        md.append("|" + "|".join((row["case"], row["side"], row["step"],
                                  labels[row["status"]], str(row.get("seconds", "")), note, row.get("shot", ""))) + "|")
    content = "\n".join(md) + "\n"
    (root / "summary.md").write_text(content, encoding="utf8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as out:
            out.write(content)
    # An incomplete acceptance suite must not make a release gate green.
    return 1 if counts["fail"] or counts["not_run"] or len(pair) != 2 else 0


if __name__ == "__main__":
    sys.exit(summary(Path(sys.argv[1])))
