"""Exercise the bundled Tor without allowing bootstrap traffic on the hosted runner."""
import os
import pathlib
import signal
import socket
import subprocess
import sys
import time

from peer import IPC, status, wait

app = pathlib.Path(sys.argv[1]).resolve(strict=True)
cwd = app.parent
profile = cwd / "José 用户"
profile.mkdir()
tor = profile / "neroshop/tor"
hostname = tor / "hidden_service/hostname"


def tor_running():
    result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq tor.exe", "/FO", "CSV", "/NH"],
                            capture_output=True, check=True, timeout=10)
    return b'"tor.exe"' in result.stdout.lower()


def close_console(pid):
    # Attach from a helper so the test driver keeps its own console.
    code = """
import ctypes, sys
k = ctypes.windll.kernel32
k.FreeConsole()
assert k.AttachConsole(int(sys.argv[1]))
k.GetConsoleWindow.restype = ctypes.c_void_p
window = k.GetConsoleWindow()
k.FreeConsole()
assert window and ctypes.windll.user32.PostMessageW(ctypes.c_void_p(window), 0x10, 0, 0)
"""
    subprocess.run([sys.executable, "-c", code, str(pid)], check=True, timeout=15)


def run(mode):
    print("Starting", mode)
    assert not tor_running()
    flags = {"break": subprocess.CREATE_NEW_PROCESS_GROUP, "console": subprocess.CREATE_NEW_CONSOLE}
    proc = subprocess.Popen([str(app / "neroshopd.exe"), "--tor"], cwd=cwd,
                            env=dict(os.environ, LOCALAPPDATA=str(profile)), creationflags=flags.get(mode, 0))

    def started():
        assert proc.poll() is None, proc.returncode
        if hostname.exists() and hostname.read_text().strip().endswith(".onion"):
            return tor_running()

    try:
        wait(started, 75)
        address = hostname.read_text().strip()
        config = (tor / "torrc").read_text()
        assert "DataDirectory data\n" in config and "HiddenServiceDir hidden_service\n" in config
        # Even with outbound traffic blocked, the daemon opens IPC after its bootstrap wait.
        def ipc():
            assert proc.poll() is None, proc.returncode
            try:
                return socket.create_connection(("127.0.0.1", IPC), 5)
            except OSError:
                return None

        with wait(ipc, 60) as client:
            assert status(client)["host"] == address
            assert tor_running()
            if mode == "kill":
                subprocess.run(["taskkill", "/F", "/PID", str(proc.pid)], check=True, timeout=15)
            elif mode == "break":
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            elif mode == "console":
                close_console(proc.pid)
        code = proc.wait(90 if mode == "exit" else 30)
        if mode == "exit":
            assert code == 0, code
        start = time.monotonic()
        wait(lambda: not tor_running(), 45)
        print(f"PASS {mode}, Tor gone after {time.monotonic() - start:.1f}s")
        return address
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(15)


if sys.argv[2] == "restart":
    assert run("exit") == run("exit")
    print("PASS stable onion after restart")
else:
    run(sys.argv[2])
