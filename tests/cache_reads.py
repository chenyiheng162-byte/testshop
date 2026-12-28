"""Run from the repo root. Exercise the daemon's SQLite path without a wallet or network."""
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

node = Path("src/core/protocol/p2p/node.cpp").read_text()
rpc = Path("src/core/protocol/rpc/protobuf.cpp").read_text()
daemon = Path("src/daemon/main.cpp").read_text()


# Compile the node's actual cache methods, daemon startup and local get branch.
# Stub only the path resolver and node construction. No peer or wallet startup.
methods = "\n".join(re.findall(
    r"^(?:bool|int|std::string) Node::(?:get|has_key|get_local|get_cached|has_key_cached|cache)\(.*?^}",
    node, re.M | re.S))
startup = daemon[daemon.index("    db::Sqlite3 * database = neroshop::get_database();"):daemon.index("    // Start TorManager")]
start = rpc.index("\n", rpc.index('if (!ipc_mode || args_map.count("local")'))
lookup = rpc[start:rpc.index("if (value.empty())", start)]
# Only the lookup cost is under test. The fixture values never expire.
if "node.prune_if_stale(" in lookup:
    methods += "\nbool Node::prune_if_stale(const std::string&, const std::string&) { return false; }\n"
source = r'''
#include "src/core/tools/logger.hpp"
#include <filesystem>
#include "src/core/protocol/p2p/node.hpp"

namespace neroshop {
int paths = 0;
std::string test_directory() {
    ++paths;
    return std::filesystem::absolute("datastore").string();
}
}
#define get_default_database_path test_directory
#include "src/core/database/database.cpp"
using namespace neroshop;

namespace neroshop {
class SamClient {};
class Socks5Client {};
class KeyMapper {};
class RoutingTable {};
Node::Node(const std::string&, uint16_t) { data["memory"] = "ram"; }
Node::~Node() = default;
''' + methods + r'''
}

std::string local(Node& node, const std::string& key) {
''' + lookup + r'''
    return value;
}

int main(int argc, char **argv) {
    Logger::instance().set_log_to_file(false);
''' + startup + r'''
    Node node("", 0);
    if (argc != 2 || !database->table_exists("hash_table") || node.get_cached("key") != argv[1])
        return 1;
    if (!node.cache("key", "updated") || !node.cache("memory", "disk")) return 1;
    int statements = 0;
    sqlite3_trace_v2(database->get_handle(), SQLITE_TRACE_STMT,
        [](unsigned, void *count, void *, void *) {
            ++*static_cast<int *>(count);
            return 0;
        }, &statements);
    bool ok = true;
    auto check = [&](const std::string& key, const std::string& expected, int queries) {
        const int before = paths;
        statements = 0;
        const auto result = local(node, key);
        std::cout << key << ": " << statements << " statements, " << paths - before << " path resolutions\n";
        if (result != expected || statements != queries || paths != before) ok = false;
    };
    check("key", "updated", 1);
    check("absent", "", 1);
    check("memory", "ram", 0);
    statements = 0;
    if (!node.has_key_cached("key") || node.has_key_cached("absent") || statements != 2) ok = false;
    sqlite3_trace_v2(database->get_handle(), 0, nullptr, nullptr);
    if (!ok || paths != 1) {
        std::cerr << "Unexpected value or count. Total path resolutions: " << paths << "\n";
        return 1;
    }
    return 0;
}
'''

with tempfile.TemporaryDirectory(dir=".") as tmp:
    root = Path(tmp).resolve()
    exe = root / "cache_reads"
    subprocess.run(["c++", "-std=c++17", "-pthread", "-DFMT_HEADER_ONLY", "-I.",
                    "-Iexternal/json/single_include", "-Iexternal/fmt/include",
                    "src/core/database/sqlite3/sqlite3.cpp", "-x", "c++", "-", "-lsqlite3",
                    "-o", str(exe)], input=source, text=True, check=True)

    def run(home, expected):
        home.mkdir(exist_ok=True)
        subprocess.run([exe, expected], cwd=home, check=True)

    first, second = root / "first", root / "second"
    db = first / "datastore/data.sqlite3"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as old:
        old.executescript("CREATE TABLE hash_table(key TEXT, value TEXT, UNIQUE(key));"
                          "INSERT INTO hash_table VALUES('key','original');")
    old.close()
    run(first, "original")
    run(second, "")
    run(first, "updated")
    db.unlink()
    run(first, "")
    # A daemon that never cached a value could have mappings but no hash_table.
    with sqlite3.connect(db) as old:
        old.executescript("DROP TABLE hash_table;"
                          "INSERT INTO mappings VALUES('shoe', 'saved', 'listing');")
    old.close()
    run(first, "")
    with sqlite3.connect(db) as upgraded:
        if upgraded.execute("SELECT key FROM mappings").fetchall() != [("saved",)]:
            raise RuntimeError("Lost old mappings")
    upgraded.close()
