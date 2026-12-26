"""neroshopd --tor from the unpacked release zip, on Windows. The seed onions are mapped to 127.0.0.1
in torrc, which Tor refuses, so nothing reaches the seed nodes. No listings are published."""
import os, shutil, socket, subprocess, sys, time, zipfile, pathlib

SEEDS = ["testkdb44e3v5bh2svemcwnghh4ns372yzyzmqke65kahryoqb565pid.onion",
         "k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion"]
ZIP = sys.argv[1]
GUI = "--gui" in sys.argv
WIN = os.environ.get("SystemRoot", r"C:\Windows")
BASE = pathlib.Path("D:/v")

def pids(name):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout
    return [int(l.split('","')[1]) for l in out.splitlines() if l.lower().startswith(f'"{name}"')]

def wait(cond, secs):
    end = time.time() + secs
    while time.time() < end:
        v = cond()
        if v: return v
        time.sleep(0.5)
    return cond()

def read(p):
    return p.read_text("utf-8", "replace") if p.exists() else ""

def cleanup():
    # only processes of this throwaway CI machine
    for p in pids("neroshop.exe") + pids("neroshopd.exe") + pids("tor.exe"):
        subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True)
    wait(lambda: not pids("tor.exe") and not pids("neroshopd.exe"), 15)

class Case:
    def __init__(self, name, profile=None):
        self.root = BASE / name
        shutil.rmtree(self.root, ignore_errors=True)
        zipfile.ZipFile(ZIP).extractall(self.root)
        self.app = self.root / "neroshop"
        self.profile = profile or self.root / "profile"
        self.profile.mkdir(parents=True, exist_ok=True)
        self.tor = self.profile / "neroshop" / "tor"
        self.log = self.tor / "data" / "tor.log"
        self.n = 0

    def start(self, cwd):
        self.n += 1
        self.out = self.root / f"d{self.n}.out"
        env = dict(os.environ, LOCALAPPDATA=str(self.profile), PATH=f"{WIN}\\system32;{WIN}")
        with open(self.out, "wb") as f:
            return subprocess.Popen([str(self.app / "neroshopd.exe"), "--tor"], cwd=cwd or self.app, env=env, stdout=f, stderr=subprocess.STDOUT)

    def prepare(self, cwd=None):
        """First run with tor.exe blocked by the firewall, to get torrc, then block the seeds in it."""
        rule = ["netsh", "advfirewall", "firewall"]
        subprocess.run(rule + ["add", "rule", "name=x2block", "dir=out", "action=block", f"program={self.app}\\tor\\tor.exe"], check=True, capture_output=True)
        d = self.start(cwd)
        ok = bool(wait(lambda: pids("tor.exe"), 20))
        time.sleep(3)
        d.kill(); d.wait(); cleanup()
        subprocess.run(rule + ["delete", "rule", "name=x2block"], check=True, capture_output=True)
        torrc = self.tor / "torrc"
        if not torrc.exists(): return False
        with open(torrc, "ab") as f:
            f.write("".join(f"\nMapAddress {s} 127.0.0.1" for s in SEEDS).encode() + b"\n")
        self.log.unlink(missing_ok=True)
        return ok

def boot(c, d):
    ok = bool(wait(lambda: "Bootstrapped 100%" in read(c.log) or d.poll() is not None, 90)) and "Bootstrapped 100%" in read(c.log)
    time.sleep(10)
    if not ok: return "no 100% bootstrap"
    if d.poll() is not None: return f"neroshopd exited ({d.returncode})"
    if not pids("tor.exe"): return "tor.exe not running"
    return None

def normal_exit(c, d):
    try:
        s = socket.create_connection(("127.0.0.1", 50880), 10); time.sleep(2); s.close()
        code = d.wait(60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"neroshopd did not exit: {e}"
    if code != 0: return f"neroshopd exit code {code}"
    if not wait(lambda: not pids("tor.exe"), 10): return "tor.exe left behind"
    return None

def scenario_exit(c, cwd=None):
    if not c.prepare(cwd): return "tor.exe did not start"
    d = c.start(cwd)
    return boot(c, d) or normal_exit(c, d)

def scenario_restart(c):
    if not c.prepare(): return "tor.exe did not start"
    names = []
    for _ in range(2):
        d = c.start(None)
        err = boot(c, d) or normal_exit(c, d)
        if err: return err
        names.append(read(c.tor / "hidden_service" / "hostname").strip())
    if not names[0].endswith(".onion") or names[0] != names[1]: return "onion address missing or changed"
    return None

def scenario_kill(c):
    if not c.prepare(): return "tor.exe did not start"
    d = c.start(None)
    err = boot(c, d)
    if err: return err
    subprocess.run(["taskkill", "/F", "/PID", str(d.pid)], check=True, capture_output=True)
    t = time.time()
    if not wait(lambda: not pids("tor.exe"), 45): return "tor.exe still running 45 s after neroshopd was killed"
    print(f"    tor.exe gone {time.time() - t:.0f} s after the kill")
    return None

def scenario_gui(c):
    if not c.prepare(): return "tor.exe did not start"
    env = dict(os.environ, PATH=f"{WIN}\\system32;{WIN}")
    g = subprocess.Popen([str(c.app / "neroshop.exe")], cwd="C:\\", env=env)
    time.sleep(45)
    state = {n: bool(pids(n)) for n in ("neroshop.exe", "neroshopd.exe", "tor.exe")}
    if not all(state.values()): return f"running after 45 s: {state}"
    if "Bootstrapped 100%" not in read(c.log): return "no 100% bootstrap"
    subprocess.run(["taskkill", "/PID", str(g.pid)], capture_output=True)  # asks the window to close
    if not wait(lambda: not pids("neroshop.exe") and not pids("neroshopd.exe") and not pids("tor.exe"), 30):
        return f"left after closing: { {n: bool(pids(n)) for n in state} }"
    return None


import signal
def scenario_event(c, how):
    if not c.prepare(): return "tor.exe did not start"
    env = dict(os.environ, LOCALAPPDATA=str(c.profile), PATH=f"{WIN}\\system32;{WIN}")
    out = c.root / "ev.out"
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if how == "ctrl-break" else subprocess.CREATE_NEW_CONSOLE
    d = subprocess.Popen([str(c.app / "neroshopd.exe"), "--tor"], cwd=c.app, env=env, creationflags=flags)
    err = boot(c, d)
    if err: return err
    if how == "ctrl-break":
        d.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        # close the console window of neroshopd, as a user clicking X would
        code = ("import ctypes,sys;k=ctypes.windll.kernel32;u=ctypes.windll.user32;k.FreeConsole();"
                "a=k.AttachConsole(int(sys.argv[1]));k.GetConsoleWindow.restype=ctypes.c_void_p;h=k.GetConsoleWindow();"
                "k.FreeConsole();r=u.PostMessageW(ctypes.c_void_p(h),0x10,0,0) if h else 0;sys.exit(0 if a and r else 1)")
        r = subprocess.run([sys.executable, "-c", code, str(d.pid)])
        if r.returncode: return "could not post WM_CLOSE to the console"
    if not wait(lambda: d.poll() is not None, 30): return "neroshopd still running"
    if not wait(lambda: not pids("tor.exe"), 45): return "tor.exe left behind"
    return None

sys.stdout.reconfigure(encoding="utf-8")
results = {}
def run(group, label, fn):
    cleanup()
    try: err = fn()
    except Exception as e: err = repr(e)
    results.setdefault(group, []).append(err)
    print(f"[{'ok' if not err else 'FAIL'}] {group} / {label}" + (f": {err}" if err else ""), flush=True)
    if err:
        for f in sorted(BASE.glob("**/d*.out"), key=os.path.getmtime)[-1:]: print(read(f)[-1500:])
    cleanup()

for how in ("ctrl-break", "console closed"):
    for i in (1, 2, 3): run(how, i, lambda: scenario_event(Case(f"e {how[0]}{i}"), how))
for g, r in results.items(): print(f"SUMMARY  {g}: {sum(not e for e in r)}/{len(r)}")
sys.exit(1 if any(e for r in results.values() for e in r) else 0)
