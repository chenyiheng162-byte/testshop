"""Offline C++17 checks. Add --negative to prove each socketpair case can fail."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--negative", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
header = Path("core/market/image_transfer.hpp")
dispatcher = Path("core/protocol/rpc/image_rpc.hpp")
router = (root / "src" / dispatcher).read_text()
source = (root / "src" / header).read_text()
cases = [
    ("first-block-only", "std::string bytes;\n    bytes.reserve(r.manifest.size);",
     "return get(0);\n    std::string bytes;", ["large", "offline"]),
    ("skip-buyer-check", "return verify(r.manifest, bytes) ? base64_encode(bytes) : std::string{};",
     "return base64_encode(bytes);", ["corrupt"]),
    ("retry-missing", "if (reply.size() != (n + 2) / 3 * 4) return {};",
     "if (reply.size() != (n + 2) / 3 * 4) continue;", ["disconnect", "legacy", "offline"]),
    ("reuse-assembly", "std::string bytes;\n    bytes.reserve(r.manifest.size);",
     "static std::string bytes;\n    bytes.reserve(r.manifest.size);", ["repeat"]),
    ("retry-provider", "!tried.insert(peer.address).second", "false", ["legacy", "offline"]),
]

with tempfile.TemporaryDirectory(dir=root) as d:
    path = Path(d)
    os.environ.update(TMPDIR=d, CLANG_MODULE_CACHE_PATH=str(path / "cache"))
    nice = ["nice", "-n", "15"]
    cxx = [*nice, os.getenv("CXX", "c++"), "-std=c++17", "-O0", "-pthread",
           "-DFMT_HEADER_ONLY", "-I", d, "-I", root / "src", "-I", root / "src/core/market",
           "-isystem", root / "external/json/single_include", "-isystem", root / "external/fmt/include"]
    libs = ["-lcrypto", "-lz"]
    if "OPENSSL_PREFIX" in os.environ:
        prefix = Path(os.environ["OPENSSL_PREFIX"])
        cxx.extend(["-I", prefix / "include"])
        libs.insert(0, "-L" + str(prefix / "lib"))

    def run(*command, **kwargs):
        return subprocess.run(command, cwd=d, timeout=60, **kwargs)

    for obj in ["tools/base64", "crypto/sha3"]:
        run(*cxx, "-c", root / f"src/core/{obj}.cpp", "-o", f"{Path(obj).name}.o", check=True)

    def build(test):
        run(*cxx, root / "tests" / test, "base64.o", "sha3.o", *libs, "-o", "probe", check=True)

    for test in ("image_validation", "images/transfer", "images/image_rpc", "images/socketpair"):
        build(test + ".cpp")
        fixture = [Path(test).name] if test in ("images/transfer", "images/image_rpc") else []
        run(*nice, "./probe", *fixture, check=True)
    if not args.negative:
        raise SystemExit(0)

    # Change only disposable copies. Compilation errors and timeouts are not negative controls.
    (path / header).parent.mkdir(parents=True)
    (path / dispatcher).parent.mkdir(parents=True)
    (path / "core/protocol/p2p").symlink_to(root / "src/core/protocol/p2p", target_is_directory=True)
    for name, needle, mutation, matches in cases:
        if source.count(needle) + router.count(needle) != 1:
            raise SystemExit(f"{name}: update the mutation for this new source")
        (path / header).write_text(source.replace(needle, mutation))
        (path / dispatcher).write_text(router.replace(needle, mutation))
        build("images/socketpair.cpp")
        for case in matches:
            result = run(*nice, "./probe", case, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(f"{name}/{case} (exit {result.returncode})\n{result.stdout}", flush=True)
            if result.returncode != 1 or "FAIL " not in result.stdout:
                raise SystemExit(f"{name}/{case} did not fail as expected")
