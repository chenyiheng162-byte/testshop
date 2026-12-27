"""Run the listing model's reply and timer handlers with a manual clock, without Qt."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/gui/listings_model.cpp").read_text()


def method(name):
    start = source.index("void ListingsModel::" + name + "(")
    return source[start:source.index("\n}", start) + 2] + "\n"


with tempfile.TemporaryDirectory(dir=root) as directory:
    path = Path(directory)
    methods = method("reload") + method("onLoaded") + method("cancelAll")
    if "void ListingsModel::retryMissing(" in source:
        assert "connect(&retryTimer, &QTimer::timeout, this, &ListingsModel::retryMissing)" in source
        assert "retryTimer.setSingleShot(true)" in source
        methods += method("scheduleRetry") + method("retryMissing")
    else:
        # On the unpatched sources there is no timer to fire.
        methods += "void ListingsModel::retryMissing() { std::abort(); }\n"
    (path / "handlers.inc").write_text(methods)
    env = dict(os.environ, TMPDIR=directory, CLANG_MODULE_CACHE_PATH=str(path / "cache"))
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-I", directory,
                    root / "tests/listing_retry.cpp", "-o", path / "check"], check=True, env=env)
    subprocess.run([path / "check"], check=True, timeout=10)
