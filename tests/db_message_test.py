"""Compile the real message path with a separate daemon thread and no sockets."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
core = root / "src/core"


def function(path, name):
    source = path.read_text()
    start = source.index(name)
    return source[source.rindex("\n", 0, start):source.index("\n}", start) + 2] + "\n"


with tempfile.TemporaryDirectory() as tmp:
    client = core / "protocol/transport/client.cpp"
    transport = client.read_text()
    checked = "RequestFailure Client::exchange(" in transport
    methods = ["Client::request(", "Client::put("]
    if checked:
        methods.extend(["Client::fail_request(", "Client::exchange("])
    if "Client::keep_late_value(" in transport:
        methods.append("Client::keep_late_value(")
    handler = (core / "protocol/rpc/protobuf.cpp").read_text()
    Path(tmp, "message.inc").write_text(
        handler[handler.index("namespace neroshop {"):handler.rindex("#endif")]
        + "namespace neroshop {\n"
        + function(core / "protocol/p2p/node.cpp", "int Node::cache(")
        + "".join(function(client, name) for name in methods)
        + function(core / "market/user.cpp", "User::send_message(")
        + "}\n"
        + function(root / "src/gui/user_manager.cpp", "UserManager::sendMessage("))
    exe = Path(tmp) / "check"
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-DNEROSHOP_USE_PROTOBUF",
                    *(["-DCHECKED_SEND"] if checked else []),
                    "-Isrc/core", "-Iexternal/json/single_include", "-I" + tmp,
                    "tests/db_message_test.cpp", "src/core/protocol/p2p/key_mapper.cpp",
                    "-pthread", "-lsqlite3", "-o", str(exe)], cwd=root, check=True)
    raise SystemExit(subprocess.run([exe], cwd=tmp, timeout=25).returncode)
