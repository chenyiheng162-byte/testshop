#!/usr/bin/env python3
"""build.py <repo> <workdir> <daemon|loader|model> [sanitizer]   Compiles the real sources; what needs a network, database or Qt is replaced by test/overlay and test/qt."""
import pathlib, shutil, subprocess, sys
repo, work = (pathlib.Path(a).resolve() for a in sys.argv[1:3]); what = sys.argv[3]; san = sys.argv[4:]
here = pathlib.Path(__file__).resolve().parent
shutil.rmtree(work, ignore_errors=True); shutil.copytree(repo / "src", work / "src")
(work / "build/pb").mkdir(parents=True); (work / "build/pb/message.pb.h").write_text('#include "' + str(here / "message.pb.h") + '"\n')
core = work / "src/core"
shutil.copy(here / "overlay/node.hpp", core / "protocol/p2p/node.hpp"); shutil.copy(here / "overlay/database.hpp", core / "database/database.hpp")
for f in ("protocol/p2p/routing_table.hpp", "network/tor_manager.hpp"): (core / f).write_text("#pragma once\n")
src = (repo / "src/core/protocol/p2p/node.cpp").read_text()
def cut(n, s=src, until="\n}\n"):
    i = s.index("\n" + n); return s[i:s.index(until, i) + len(until)]
names = ["void Node::add_provider(", "void Node::remove_provider(", "std::deque<Peer> Node::get_providers(", "void Node::provider_unanswered(", "void Node::heard_from(", "std::string Node::send_get(", "std::deque<Peer> Node::send_get_providers("]
if "void Node::send_queries(" in src: names.append("void Node::send_queries(")
(work / "body.inc").write_text("".join(cut(n) for n in names if "\n" + n in src))  # some exist only with other patches applied; (work / "tid.inc").write_text(cut("static std::string generate_transaction_id()"))
m = (repo / "src/daemon/main.cpp").read_text()
(work / "ipc.inc").write_text((cut("void ipc_session(", m) if "void ipc_session(" in m else "") + cut("void ipc_server(", m))
flags = ["-std=c++17", "-O1", "-g", "-w",  "-D__gnu_linux__", "-DNEROSHOP_USE_SYSTEM_SOCKETS", "-DNEROSHOP_USE_PROTOBUF", "-DREAL_CONFIG", "-I", str(work), "-I", str(here), "-I", str(core / "tools"), "-I", str(repo / "external/json/single_include"), "-I", str(repo / "external/fmt/include"), "-DFMT_HEADER_ONLY", "-lsqlite3", "-lpthread"]
if "if (response_msg.has_error()) {" not in (repo / "src/core/protocol/rpc/protobuf.cpp").read_text(): flags.append("-DNO_ERROR_TID")
if "void Node::send_queries(" not in src: flags.append("-DNEROSHOP_DHT_QUERY_THREADS=1")
if san: flags.append("-fsanitize=" + san[0])
tr = core / "protocol/transport"
files = {"daemon": [here / "daemon_sim.cpp", core / "protocol/rpc/protobuf.cpp", tr / "server.cpp", tr / "client.cpp"],
         "old": [here / "old_gui.cpp", tr / "client.cpp"],
         "loader": [here / "loader_test.cpp", work / "src/gui/value_loader.cpp", tr / "client.cpp"],
         "model": [here / "model_test.cpp", work / "src/gui/listings_model.cpp", work / "src/gui/value_loader.cpp", tr / "client.cpp"]}[what.replace("qtmodel", "model")]
if what in ("model", "qtmodel"):
    (work / "src/gui/backend.hpp").write_text((here / "qt/backend_stub.hpp").read_text()); (work / "src/gui/currency_rate_provider.hpp").write_text("#pragma once\n#include <QObject>\n#include <QString>\nstruct CurrencyExchangeRatesProvider { static CurrencyExchangeRatesProvider* instance() { static CurrencyExchangeRatesProvider p; return &p; } double getPrice(const QString&, const QString&) const { return 200; } };\n")
    h = (work / "src/gui/listings_model.hpp").read_text(); (work / "listings_model.hpp_").write_text('#define private public\n#include "src/gui/listings_model.hpp"\n#undef private\n')
    b = (repo / "src/gui/backend.cpp").read_text(); (work / "filters.inc").write_text(cut("bool neroshop::Backend::hasNsfwTag(", b) + cut("bool neroshop::Backend::isIllicitItem(", b))
    if what == "model": flags = ["-I", str(here / "qt"), "-I", str(work / "src/gui")] + flags
    else: # the real Qt 5
        for h in ("listings_model", "enum_wrapper"): subprocess.check_call(["/usr/lib/qt5/bin/moc", *subprocess.check_output(["pkg-config", "--cflags", "Qt5Core", "Qt5Qml"], text=True).split(), str(work / f"src/gui/{h}.hpp"), "-o", str(work / f"moc_{h}.cpp")]); files.append(work / f"moc_{h}.cpp")
        flags = ["-DREAL_QT", "-fPIC", "-I", str(work / "src/gui")] + flags + subprocess.check_output(["pkg-config", "--cflags", "--libs", "Qt5Core", "Qt5Qml", "Qt5Test"], text=True).split()
sys.exit(subprocess.call(["c++", *map(str, files), *flags, "-o", str(work / what)]))
