"""Resolve a pair once, before opening any downloaded package."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from urllib.parse import quote
import zipfile

ARTIFACTS = {"linux": "neroshop-linux-x86_64", "windows": "neroshop-windows-x86_64"}
FILES = {"linux": "neroshop-x86_64.AppImage", "windows": "neroshop-windows-x86_64.zip"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def choose(runs, repo, platform, branch="ci/beta"):
    require(runs, "No successful " + branch + " run")
    run = runs[0]  # Do not fall back to a stale run if its artifact has expired.
    require(run["head_branch"] == branch and run["conclusion"] == "success"
            and run["status"] == "completed" and run["head_repository"]["full_name"] == repo
            and run["repository"]["full_name"] == repo
            and run["path"] == ".github/workflows/" + platform + ".yml"
            and type(run["id"]) is int and run["id"] > 0
            and re.fullmatch("[0-9a-f]{40}", run["head_sha"]), "Unexpected build identity")
    return {"run": run["id"], "sha": run["head_sha"], "artifact": ARTIFACTS[platform]}


def api(route):
    return json.loads(subprocess.check_output(["gh", "api", route], timeout=60))


def pinned(run, repo, platform):
    """A build named by run id, from this repository, whatever its branch or workflow."""
    require(run["conclusion"] == "success" and run["status"] == "completed"
            and run["head_repository"]["full_name"] == repo
            and run["repository"]["full_name"] == repo
            and type(run["id"]) is int and run["id"] > 0
            and re.fullmatch("[0-9a-f]{40}", run["head_sha"]), "Unexpected build identity")
    return {"run": run["id"], "sha": run["head_sha"], "artifact": ARTIFACTS[platform]}


def resolve():
    repo = os.environ["GITHUB_REPOSITORY"]
    pair = {}
    for platform in FILES:
        base = f"repos/{repo}/actions"
        number = os.environ.get("CROSS_" + platform.upper() + "_RUN")
        if number:
            require(number.isdigit(), "Run id must be a number")
            build = pinned(api(f"{base}/runs/{number}"), repo, platform)
        else:
            branch = os.environ.get("CROSS_" + platform.upper() + "_BRANCH") or "ci/beta"
            query = (f"{base}/workflows/{platform}.yml/runs?branch={quote(branch, safe='')}"
                     "&status=success&per_page=1")
            build = choose(api(query)["workflow_runs"], repo, platform, branch)
        arts = api(f"{base}/runs/{build['run']}/artifacts?per_page=100")["artifacts"]
        matches = [a for a in arts if a["name"] == build["artifact"]]
        require(len(matches) == 1 and not matches[0]["expired"], "Missing or expired artifact")
        build["artifact_id"] = int(matches[0]["id"])
        pair[platform] = build
    print(json.dumps(pair))
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("pair=" + json.dumps(pair, separators=(",", ":")), file=out)


def verify(folder, side):
    name = FILES[side]
    package = folder / name
    checksum = folder / (name + ".sha256")
    require(all(p.is_file() and not p.is_symlink() and p.stat().st_size > 0
                for p in (package, checksum)), "Missing package or checksum")
    require(checksum.stat().st_size < 512, "Invalid checksum file")
    match = re.fullmatch(r"([0-9a-f]{64}) [ *]" + re.escape(name) + r"\n?", checksum.read_text())
    require(match, "Invalid checksum line")
    digest = hashlib.sha256()
    with package.open("rb") as src:
        for chunk in iter(lambda: src.read(1048576), b""):
            digest.update(chunk)
    require(digest.hexdigest() == match[1], "SHA256 mismatch")
    return package, match[1]


def unpack_windows(path, target):
    seen = set()
    target.mkdir()
    with zipfile.ZipFile(path) as bundle:
        require(sum(f.file_size for f in bundle.infolist()) < 3 * 1024**3, "Unexpected zip size")
        for entry in bundle.infolist():
            parts = entry.filename.rstrip("/").split("/")
            require(parts[0] == "neroshop" and all(
                p and not p.endswith((" ", ".")) and not re.search(r'[\\:\x00-\x1f]', p)
                and not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", p)
                for p in parts) and not stat.S_ISLNK(entry.external_attr >> 16)
                and entry.filename.casefold() not in seen, "Unsafe archive member")
            seen.add(entry.filename.casefold())
        bundle.extractall(target)


def inventory(base, names):
    for name in names:
        f = base / name
        require(f.resolve().is_relative_to(base.resolve()) and f.is_file() and f.stat().st_size,
                "Missing packaged file " + name)


if __name__ == "__main__":
    if sys.argv[1:] == ["resolve"]:
        resolve()
    else:
        sys.exit("Usage: packages.py resolve")
