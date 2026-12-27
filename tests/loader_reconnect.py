"""Compile the real loader with a scripted daemon client and no protobuf."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/gui/value_loader.cpp").read_text()
with tempfile.TemporaryDirectory(dir=root) as directory:
    path = Path(directory)
    (path / "loader.inc").write_text("\n".join(
        line for line in source.splitlines() if not line.startswith('#include "../core/')
    ) + "\n")
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-pthread",
                    "-I", directory, "-I", root / "src/gui", root / "tests/loader_reconnect.cpp",
                    "-o", path / "check"], check=True)
    subprocess.run([path / "check"], check=True, timeout=15)
