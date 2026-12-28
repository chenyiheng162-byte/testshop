"""Start, create a wallet, sync, close. Keeps evidence of a window that will not exit."""
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import time

import rpc
from peer import Peer
from results import Evidence, Observation, check
from window import Window, wait

CYCLES = 4


def native_windows(pid):
    """Every top-level Win32 window of the process, including ones Qt does not list."""
    user32, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            title, cls = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128)
            user32.GetWindowTextW(hwnd, title, 128)
            user32.GetClassNameW(hwnd, cls, 128)
            found.append(dict(title=title.value, cls=cls.value,
                              visible=bool(user32.IsWindowVisible(hwnd)),
                              enabled=bool(user32.IsWindowEnabled(hwnd)),
                              hung=bool(user32.IsHungAppWindow(hwnd))))
        return True
    user32.EnumWindows(visit, 0)
    return found


def cpu_times(pid):
    script = (f"(Get-Process -Id {pid}).Threads | ForEach-Object "
              "{ '{0} {1} {2}' -f $_.Id,[int]$_.TotalProcessorTime.TotalMilliseconds,$_.ThreadState }")
    out = sp.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                 text=True, timeout=30, env=dict(os.environ))
    return out.stdout.split("\n")


def desktop(path):
    script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
              "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
              "$i=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
              "$g=[System.Drawing.Graphics]::FromImage($i);"
              "$g.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size);"
              f"$i.Save('{path}')")
    sp.run(["powershell", "-NoProfile", "-Command", script], timeout=30, check=False)


def diagnose(w, tag, record):
    pid, root = w.process.pid, w.ev.root
    record["win32_windows"] = native_windows(pid)
    try:
        record["qt_state"] = w.ask("state", optional=True)
    except Exception as exc:  # No answer means the GUI thread is not serving events
        record["qt_state"] = "no answer: " + type(exc).__name__
    record["cpu_before"] = cpu_times(pid)
    desktop(root / (tag + "-desktop.png"))
    gdb = os.environ["CROSS_GDB"]
    for sample in (1, 2):
        if w.process.poll() is not None:
            return
        with (root / f"{tag}-stack{sample}.txt").open("wb") as out:
            sp.run([gdb, "-p", str(pid), "-batch", "-ex", "set pagination off", "-ex", "info sharedlibrary",
                    "-ex", "thread apply all bt 40", "-ex", "detach"],
                   stdin=sp.DEVNULL, stdout=out, stderr=out, timeout=120)
        time.sleep(10)
    if w.process.poll() is None:
        record["cpu_after"] = cpu_times(pid)


def close(w, tag):
    record = {"cycle": tag}
    w.ev.data.setdefault("closes", []).append(record)
    w.mark.unlink(missing_ok=True)
    before = w.ask("state")
    record["before"] = {k: before[k] for k in ("close_events", "modal", "widgets", "loop_level")}
    record["visible_before"] = [x["title"] for x in before["windows"] if x["visible"]]
    began = time.monotonic()
    w.ask("close")
    try:
        record["exit"] = w.process.wait(timeout=20)
    except sp.TimeoutExpired:
        record["stuck"] = True
        diagnose(w, tag, record)
        try:
            record["exit"] = w.process.wait(timeout=60)
        except sp.TimeoutExpired:
            w.process.kill()
            record["exit"] = "killed"
    record["seconds"] = round(time.monotonic() - began, 1)
    record["about_to_quit"] = w.mark.is_file()
    w.disconnect()
    w.ev.save()
    return not record.get("stuck") and record["exit"] == 0


def main(root):
    check(os.environ.get("CROSS_FIREWALL") == "active", "Windows firewall wrapper required")
    ev = Evidence(root / "evidence", "windows-2022", "windows")
    ev.data["case"] = "sync-close"
    w = Window("windows", ev)
    w.mark = Path("quit.mark").absolute()
    w.env["CROSS_MARK"] = str(w.mark)
    bridge, ok = None, True
    try:
        w.prepare(root / "windows", root / "driver-windows")
        with ExitStack() as stack:
            (root / "bus").mkdir(exist_ok=True)
            stack.enter_context(rpc.adapter(root / "bus", False, ev.data.setdefault("stagenet", {}), save=ev.save))
            w.configure(False, True)
            bridge = Peer(w.cfg, root / "bus", "windows")
            bridge.start()
            for cycle in range(CYCLES):
                # Half the cycles with the escrow worker, as in the run that hung.
                settings = w.cfg / "settings.json"
                values = json.loads(settings.read_text("utf8")) if settings.is_file() else {}
                values["experimental_escrow"] = cycle % 2 == 0
                settings.write_text(json.dumps(values))
                w.open()
                if cycle:
                    w.login()
                else:
                    w.register(extra=True)

                def synced():
                    state = w.ask("wallet", optional=True)
                    return state.get("ok") and state["synced"] and state["connected"]
                started = time.monotonic()
                wait(synced, "wallet sync", 1500, 3)
                ev.data.setdefault("sync_seconds", []).append(round(time.monotonic() - started, 1))
                ok = close(w, f"cycle{cycle}") and ok
    except Exception as exc:
        ev.data["aborted"] = str(exc) if isinstance(exc, Observation) else type(exc).__name__
        ok = False
    finally:
        w.cleanup()
        if bridge:
            ev.data["daemon_log"] = w.daemon_log()
            bridge.stop()
        ev.save()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[3]).resolve()))
