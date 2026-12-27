"""Run this instead of hook.py on each test build. Usage: login-hook.py <repo>."""
from pathlib import Path
import runpy
import sys

# Keep the same clock, logging and driver context as the other GUI measurements.
runpy.run_path(str(Path(__file__).with_name("hook.py")))
gui = Path(sys.argv[1]) / "src/gui"
main = gui / "main.cpp"
loader = gui / "value_loader.cpp"

source = main.read_text()
mark = "    Q_INVOKABLE int now()"
assert source.count(mark) == 1
main.write_text("""#include <atomic>
std::atomic<int> benchStarted{0}, benchActive{0};
""" + source.replace(mark, """    Q_INVOKABLE int catalogStarted() { return benchStarted.load(); }
    Q_INVOKABLE int catalogActive() { return benchActive.load(); }
""" + mark))

# Count only network reads of the ten missing listings. Don't delay any worker.
source = loader.read_text()
mark = "        client->get(key, response, LOADER_TIMEOUT);"
assert source.count(mark) == 1
loader.write_text("""#include <atomic>
extern std::atomic<int> benchStarted, benchActive;
""" + source.replace(mark, """        const bool missing = key.compare(0, 7, "badc0de") == 0;
        if (missing) { ++benchActive; ++benchStarted; }
""" + mark + """
        if (missing) --benchActive;"""))
