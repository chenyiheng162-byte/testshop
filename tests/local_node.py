"""Run the local connection method with a scripted wallet and no daemon."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
core = (root / "src/core/wallet/wallet.cpp").read_text()
start = core.index("bool Wallet::daemon_connect_local(")
method = core[start:core.index("\n}", start) + 2]
manager = (root / "src/gui/wallet_manager.cpp").read_text()
methods = []
for name in ("daemonConnect", "cancelLocalProbe"):
    start = manager.index("void neroshop::WalletManager::" + name + "(")
    methods.append(manager[start:manager.index("\n}", start) + 2])
with tempfile.TemporaryDirectory(dir=root) as directory:
    path = Path(directory)
    (path / "local.inc").write_text(method + "\n")
    if "QtConcurrent::run" in methods[0]:
        (path / "manager.inc").write_text("\n".join(methods) + "\n")
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-pthread", "-I", directory,
                    root / "tests/local_node.cpp", "-o", path / "check"], check=True)
    subprocess.run([path / "check"], check=True, timeout=5)
