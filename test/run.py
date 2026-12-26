#!/usr/bin/env python3
"""Offline test: compiles the real send_get()/provider functions out of node.cpp against small stubs.
usage: run.py <repo-dir> <workdir>"""
import pathlib, re, subprocess, sys
repo, work = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); work.mkdir(parents=True, exist_ok=True)
src = (repo / "src/core/protocol/p2p/node.cpp").read_text()
fixed = "Node::provider_unanswered" in src
backoff = "Node::is_lost" in src
combined = "Node::heard_from" in src
names = ["void Node::add_provider(", "void Node::remove_provider(", "std::deque<Peer> Node::get_providers(", "std::string Node::send_get("]
if fixed: names += ["void Node::provider_unanswered("]
if fixed: names += ["void Node::heard_from("] if combined else ["void Node::provider_answered("]
if backoff: names += ["bool Node::is_lost("]
body = ""
for n in names:
    i = src.index("\n" + n); j = src.index("\n}\n", i); body += src[i:j+3]
body = body.replace("std::chrono::steady_clock", "FakeClock")
here = pathlib.Path(__file__).resolve().parent
(work / "body.inc").write_text(body)
exe = work / "t"
subprocess.check_call(["c++", "-std=c++17", "-w", "-DNEROSHOP_USE_PROTOBUF"] + (["-DFIXED"] if fixed else []) + (["-DBACKOFF"] if backoff else []) + (["-DCOMBINED"] if combined else []) +
                      ["-I", str(work), str(here / "stubs.cpp"), "-o", str(exe)])
sys.exit(subprocess.call([str(exe)]))
