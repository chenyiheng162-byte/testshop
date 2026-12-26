#!/usr/bin/env python3
"""usage: get_test.py <repo> <workdir> [bench]   Compiles the real functions out of node.cpp. "bench" uses the real 5 s timeout."""
import pathlib, subprocess, sys
repo, work = map(pathlib.Path, sys.argv[1:3]); bench = sys.argv[3:]; work.mkdir(parents=True, exist_ok=True)
here = pathlib.Path(__file__).resolve().parent
src = (repo / "src/core/protocol/p2p/node.cpp").read_text()
def cut(n):
    i = src.index("\n" + n); return src[i:src.index("\n}\n", i) + 3]
names = ["void Node::add_provider(", "void Node::remove_provider(", "std::deque<Peer> Node::get_providers(", "void Node::provider_unanswered(", "void Node::heard_from(", "std::string Node::send_get(", "std::deque<Peer> Node::send_get_providers("]
if "void Node::send_queries(" in src: names.append("void Node::send_queries(")
(work / "body.inc").write_text("".join(map(cut, names)))
(work / "tid.inc").write_text(cut("static std::string generate_transaction_id()"))
notid = [] if "if (response_msg.has_error()) {" in (repo / "src/core/protocol/rpc/protobuf.cpp").read_text() else ["-DNO_ERROR_TID"]
san = [] if bench else ["-fsanitize=" + (sys.argv[4] if len(sys.argv) > 4 else "thread"), "-g"]
subprocess.check_call(["c++", "-std=c++17", "-O1", "-w", "-DNEROSHOP_USE_PROTOBUF", "-DTIMEOUT=" + ("5000" if bench else "400"), *san, *notid, "-I", str(work), "-I", str(here), "-I", str(repo / "src/core/tools"), str(here / "get_test.cpp"), "-o", str(work / "t")])
sys.exit(subprocess.call([str(work / "t")] + bench))
