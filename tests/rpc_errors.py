"""Compile the handler without starting a daemon. Set TMPDIR to a private test directory."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/core/protocol/rpc/protobuf.cpp").read_text()
with tempfile.TemporaryDirectory() as tmp:
    # Keep the handler intact, substituting the network and database includes.
    body = source[source.index("namespace neroshop {"):source.rindex("#endif")]
    Path(tmp, "handler.inc").write_text(body)
    flags = []
    if "--real" in sys.argv:
        subprocess.run(["protoc", "-Iproto", "--cpp_out=" + tmp, "proto/message.proto"],
                       cwd=root, check=True)
        flags = ["-DREAL_PROTOBUF", tmp + "/message.pb.cc", "-lprotobuf"]
    exe = tmp + "/check"
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-I.", "-I" + tmp,
                    "tests/rpc_errors.cpp", *flags, "-o", exe], cwd=root, check=True)
    sys.exit(subprocess.run([exe], cwd=tmp).returncode)
