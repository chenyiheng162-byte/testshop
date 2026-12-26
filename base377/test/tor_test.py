#!/usr/bin/env python3
"""tor_test.py <repo> <workdir>"""
import pathlib, subprocess, sys
repo, work = map(pathlib.Path, sys.argv[1:3]); work.mkdir(parents=True, exist_ok=True); here = pathlib.Path(__file__).resolve().parent
s = (repo / "src/core/protocol/p2p/node.cpp").read_text(); i = s.index("\nvoid Node::send_query("); (work / "send_query.inc").write_text(s[i:s.index("\n}\n", i) + 3])
subprocess.check_call(["c++", "-std=c++17", "-g", "-w", "-fsanitize=thread", "-I", str(work), str(here / "tor_test.cpp"), "-o", str(work / "tor")]); sys.exit(subprocess.call([str(work / "tor")]))
