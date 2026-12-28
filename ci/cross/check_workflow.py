"""Local consistency checks, complementary to the GitHub Actions validator."""
from pathlib import Path
import ast
import json
import re
import subprocess

import yaml

from packages import ARTIFACTS
from results import SINGLES, PAIRS


class Unique(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("Duplicate YAML key")
        return result


HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
WORKFLOW = REPO / ".github/workflows/beta-cross.yml"


def shell(source):
    subprocess.run(["bash", "-n"], input=source, text=True, check=True, timeout=10)


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions for this check")
    for file in HERE.glob("*.py"):
        ast.parse(file.read_text(encoding="utf8"))
    for file in HERE.rglob("*.sh"):
        shell(file.read_text())
    assert json.loads((HERE / "driver/cross.json").read_text()) == {"Keys": ["cross"]}
    doc = yaml.load(WORKFLOW.read_text(), Loader=Unique)
    assert doc["permissions"] == {"actions": "read", "contents": "read"}
    assert doc["on"]["push"]["branches"] == ["ci/beta-cross"]
    jobs = doc["jobs"]
    done = set()
    for key, job in jobs.items():
        assert set(job.get("needs", [])) <= done
        if key != "exercise":
            assert 0 < job["timeout-minutes"] <= 90
        assert "permissions" not in job
        for step in job["steps"]:
            assert ("run" in step) != ("uses" in step)
            if step.get("uses", "").startswith("actions/checkout"):
                assert step["with"]["persist-credentials"] is False
            if "run" in step and "windows.ps1" not in step["run"]:
                shell(step["run"])
        done.add(key)
    assert jobs["report"]["if"] == "always()"
    suite = jobs["exercise"]
    assert not suite["strategy"]["fail-fast"]
    cases = suite["strategy"]["matrix"]["include"]
    assert sorted(row["case"] for row in cases) == sorted(SINGLES + PAIRS)
    for item in cases:
        case = item["case"]
        assert bool(item.get("wsl")) == (case == "native")
        if case in SINGLES:
            assert item["runner"] == case
        else:
            assert item["linux"] and item["windows"]
            assert item["runner"] == ("windows-2022" if (case == "native") else "ubuntu-24.04")
    steps = suite["steps"]
    assert suite["timeout-minutes"] == "${{ matrix.wsl && 240 || 45 }}"
    windows, = [s for s in steps if "windows.ps1" in s.get("run", "")]
    assert windows["timeout-minutes"] == "${{ matrix.wsl && 215 || 28 }}"
    assert "matrix.wsl && github.ref == 'refs/heads/ci/beta-cross'" in windows["env"]["STAGENET_SEED_1"]
    for side, name in ARTIFACTS.items():
        download, = [s for s in steps if s.get("with", {}).get("name") == name]
        assert download["if"] == "matrix." + side
        assert download["uses"] == "actions/download-artifact@v4"
        args = download["with"]
        assert args["repository"] == "${{ github.repository }}"
        assert args["path"] == "lab/" + side
        assert args["run-id"] == "${{ fromJSON(needs.resolve.outputs.pair)." + side + ".run }}"
        assert args["github-token"] == "${{ github.token }}"
    assert steps[-1]["if"] == "always()"
    assert all(p.startswith("lab/evidence/") and p.endswith(("result.json", ".png", ".txt"))
               for p in steps[-1]["with"]["path"].splitlines())
    qml = "\n".join(f.read_text(encoding="utf8") for f in (REPO / "qml").rglob("*.qml"))
    driver = (HERE / "driver/cross.cpp").read_text()
    selectors = set()
    for file in ("trade.py", "window.py"):
        selectors.update(re.findall(r'\.(?:click|control|fill)\("([A-Za-z0-9]+)"', (HERE / file).read_text()))
    selectors.update(("placeOrder", "addressField", "amountField", "sendButton", "paymentAddress",
                      "orderAmount", "backupText", "removeRecipientButton"))
    missing = [name for name in selectors if not re.search(r'\b(?:id:\s*|objectName:\s*")' + name + r"\b", qml)]
    assert not missing, missing
    assert "QQmlExpression" not in driver and "safe.save(" in driver and "grab.save(" not in driver
    assert "--network none" in (HERE / "linux.sh").read_text()
    print(f"Validated {len(jobs)} jobs, {len(cases)} scenarios and {len(selectors)} fixed QML selectors")


if __name__ == "__main__":
    main()
