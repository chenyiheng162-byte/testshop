"""Run the backend status call against a blocked fake daemon, without Qt or sockets."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/gui/backend.cpp").read_text()
qml = (root / "qml/main.qml").read_text()
start = source.index("QVariantMap neroshop::Backend::getNetworkStatus()")
end = source.index("\n}", start) + 2
code = source[start:end]
if "Backend.requestNetworkStatus()" in qml:
    start = source.index("void neroshop::Backend::requestNetworkStatus()")
    code += "\n" + source[start:source.index("\n}", start) + 2]
    assert "Backend.getNetworkStatus()" not in qml
    assert "onNetworkStatusReady" in qml
else:
    code += "\nvoid neroshop::Backend::requestNetworkStatus() { getNetworkStatus(); }"

with tempfile.TemporaryDirectory(dir=root) as directory:
    path = Path(directory)
    (path / "status.inc").write_text(code + "\n")
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-pthread", *(["-DOLD_STATUS"] if "getNetworkStatus() const" in code else []), "-I", directory,
                    root / "tests/status_poll.cpp", "-o", path / "check"], check=True)
    subprocess.run([path / "check"], check=True, timeout=10)
