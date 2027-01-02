"""Exercise TorManager's startup decision with a simulated clock and listeners."""
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
network = root / "src/core/network"
source = (network / "tor_manager.cpp").read_text()
# Use a private config directory and inspect the child command without running it.
source = (source[:source.index("    std::string program;")] +
          '    std::string program = "test-tor";\n' + source[source.index("    tor_binary = program;"):])
assert source.count("subprocess_create(command,") == 2
source = source.replace("subprocess_create(command,", "intercept(command,")
source = source.replace("neroshop::get_default_config_path()", 'std::string(".")')
source = source.replace("neroshop::get_default_tor_path()", 'std::filesystem::path("tor")')
source = source.replace("neroshop::get_hidden_service_dir_path(1)", 'std::filesystem::path("secondary")')
source = source.replace("std::chrono::steady_clock::now()", "tick")
source = source.replace("std::this_thread::sleep_for(", "advance(")
probe = re.search(r"bool TorManager::(is_external_tor_running|is_port_listening)\((.*?)\) const \{", source)
port = "port" if probe.group(2) else "socks_port"
source = (source[:probe.end()] + " return listening(" + port + ");" +
          source[source.index("\n}", probe.end()):])

prelude = r"""
#include "tor_manager.hpp"
#include <chrono>
#include <fstream>
using namespace std::chrono;
struct Launch { bool owned; };
static int intercept(const char* const command[], int, subprocess_s*) {
    for (int i = 0; command[i]; ++i)
        if (std::string(command[i]) == "__OwningControllerProcess" && command[i+1])
            throw Launch{std::to_string(getpid()) == command[i+1]};
    throw Launch{false};
}
static steady_clock::time_point tick;
static int lifetime, peer;
static int elapsed() { return duration_cast<milliseconds>(tick.time_since_epoch()).count(); }
static void advance(milliseconds t) { tick += t; if (elapsed() > 31000) std::abort(); }
static bool listening(uint16_t port) {
    if (port == TOR_HIDDEN_SERVICE_PORT) return elapsed() >= peer;
    if (port != 9052) std::abort();
    return elapsed() < lifetime;
}
"""

cases = r"""
int main() {
    std::filesystem::create_directory("tor");
    std::filesystem::create_directory("secondary");
    std::ofstream("secondary/hostname") << "second.onion\n";
    int failed = 0;
    auto check = [&](const char* name, int end, int primary, bool managed, bool launch,
                     int earliest, int latest) {
        lifetime = end; peer = primary; tick = {};
        if (managed) std::ofstream("tor/torrc") << "SocksPort 127.0.0.1:9052\n";
        else std::filesystem::remove("tor/torrc");
        neroshop::TorManager manager(9052);
        bool started = false, owned = false;
        try { manager.start_tor(); } catch (Launch e) { started = true; owned = e.owned; }
        bool ok = started == launch && manager.is_tor_external() == !launch &&
                  elapsed() >= earliest && elapsed() <= latest &&
                  (launch ? owned : manager.get_onion_address() == "second.onion");
        std::cout << name << " at " << elapsed() << " ms " << (ok ? "PASS" : "FAIL") << '\n';
        failed += !ok;
    };
    check("no listener", 0, 60000, true, true, 0, 0);
    check("previous child exits", 1200, 60000, true, true, 1200, 1700);
    check("exits at deadline", 30000, 60000, true, true, 30000, 30000);
    check("external without torrc", 60000, 60000, false, false, 0, 0);
    check("live primary", 60000, 0, true, false, 0, 0);
    check("primary comes online", 60000, 1200, true, false, 1200, 1700);
    check("persistent listener", 60000, 60000, true, false, 30000, 30000);
    return failed != 0;
}
"""
with TemporaryDirectory() as directory:
    test = Path(directory) / "test.cpp"
    test.write_text(prelude + source + cases)
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-pthread", "-I", network,
                    "-I", root / "external/subprocess.h", test, "-o", "test"], cwd=directory, check=True)
    subprocess.run(["./test"], cwd=directory, check=True, timeout=10)
