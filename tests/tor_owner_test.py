"""POSIX: exercise TorManager with a local child and a simulated SOCKS listener."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

network = Path("src/core/network")
source = (network / "tor_manager.cpp").read_text()
# Never search for or launch a system Tor. Replace the socket probe with a file.
start = source.index("    std::string tor_path = ")
stop = source.index("    tor_binary = program;", start)
source = source[:start] + '    std::string program = "./tor/tor";\n' + source[stop:]
probe = source.index("bool TorManager::is_external_tor_running() const {")
source = source[:probe] + """bool TorManager::is_external_tor_running() const {
    std::ofstream("probes", std::ios::app) << 'x';
    return std::filesystem::exists("listener");
}
}
int main(int argc, char**) {
    neroshop::TorManager manager;
    manager.start_tor();
    if (argc > 1) return manager.is_tor_external() ? 0 : 1;
    if (!manager.is_tor_running()) return 2;
    while (!std::filesystem::exists("started") || !std::filesystem::exists("stop")) usleep(10000);
}
"""
header = (network / "tor_manager.hpp").read_text().replace('#include "../../neroshop_config.hpp"', '''
constexpr unsigned NEROSHOP_P2P_DEFAULT_PORT = 9999;
namespace neroshop { std::string get_default_config_path() { return "."; } }
''')

def wait_for(path):
    deadline = time.monotonic() + 4
    while not path.exists():
        assert time.monotonic() < deadline, f"Timed out waiting for {path.name}"
        time.sleep(.02)

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / "tor_manager.cpp").write_text(source)
    (work / "tor_manager.hpp").write_text(header)
    exe = work / "daemon"
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++17", "-pthread", "-Iexternal/subprocess.h",
                    "-I" + str(network), str(work / "tor_manager.cpp"), "-o", str(exe)], check=True, timeout=45)
    tor = work / "tor/tor"
    tor.parent.mkdir()
    (tor.parent / "hidden_service").mkdir()
    (tor.parent / "hidden_service/hostname").write_text("local.onion")
    tor.write_text("#!" + sys.executable + """
import os, sys, time
from pathlib import Path
args = sys.argv[1:]
assert args[:2] == ['-f', './tor/torrc']
owner = int(args[args.index('__OwningControllerProcess')+1]) if '__OwningControllerProcess' in args else 0
if '--PidFile' in args:
    Path(args[args.index('--PidFile')+1]).write_text(str(os.getpid()))
Path('listener').touch()
Path('started').write_text(str(owner))
for _ in range(500):
    if os.getppid() != owner and owner:
        time.sleep(.4)
        Path('listener').unlink()
        if '--PidFile' in args:
            Path(args[args.index('--PidFile')+1]).unlink()
        Path('exited').touch()
        break
    time.sleep(.01)
""")
    tor.chmod(0o700)
    with subprocess.Popen([exe], cwd=work) as daemon:
        try:
            wait_for(work / "started")
            owner = int((work / "started").read_text())
        finally:
            daemon.kill()
            daemon.wait(timeout=3)
    assert owner == daemon.pid, "the spawned Tor must monitor this daemon"
    (work / "started").unlink()
    # Reopen before the old listener has noticed its owner's death.
    (work / "stop").touch()
    subprocess.run([exe], cwd=work, check=True, timeout=6)
    assert (work / "exited").exists()
    (work / "started").unlink()
    # A saved PID can now belong to someone else, even the test driver.
    (work / "listener").touch()
    (work / "tor/data/neroshopd-tor.pid").write_text(str(os.getpid()))
    (work / "probes").write_text("")
    subprocess.run([exe, "external"], cwd=work, check=True, timeout=25)
    assert not (work / "started").exists()
    assert len((work / "probes").read_text()) <= 2, "do not repeatedly probe an external listener"
    print("PASS controller PID, delayed exit, replacement and unowned listener")
