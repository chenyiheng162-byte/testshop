"""Runs neroshopd --tor from the unpacked release zip. The seed onions are mapped to 127.0.0.1 in torrc,
which Tor refuses, so nothing reaches the seed nodes. No listings are published."""
import os, socket, shutil, subprocess, sys, time, zipfile, pathlib

SEEDS = ["testkdb44e3v5bh2svemcwnghh4ns372yzyzmqke65kahryoqb565pid.onion",
         "k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion"]
ZIP = sys.argv[1]
WIN = os.environ.get("SystemRoot", r"C:\Windows")

def pids(name):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [int(l.split('","')[1]) for l in out.splitlines() if l.lower().startswith(f'"{name}"')]

def wait(cond, secs):
    end = time.time() + secs
    while time.time() < end:
        v = cond()
        if v: return v
        time.sleep(0.5)
    return cond()

def socks_reply(onion):
    c = socket.create_connection(("127.0.0.1", 9052), 5); c.settimeout(60)
    c.sendall(b"\x05\x01\x00"); c.recv(2)
    h = onion.encode()
    c.sendall(b"\x05\x01\x00\x03" + bytes([len(h)]) + h + (50881).to_bytes(2, "big"))
    r = c.recv(10); c.close()
    return r[1] if len(r) > 1 else None

def read(p):
    return p.read_text("utf-8", "replace") if p.exists() else ""

def start(app, profile, out):
    env = dict(os.environ, LOCALAPPDATA=str(profile), PATH=f"{WIN}\\system32;{WIN}")
    return subprocess.Popen([str(app / "neroshopd.exe"), "--tor"], cwd=app, env=env, stdout=out, stderr=subprocess.STDOUT)

def unpack(dest):
    shutil.rmtree(dest, ignore_errors=True)
    zipfile.ZipFile(ZIP).extractall(dest)
    return dest / "neroshop"

def run(label, root):
    fails = []
    def check(ok, what):
        print(f"  [{'ok' if ok else 'FAIL'}] {what}", flush=True)
        if not ok: fails.append(what)
    print(f"=== {label}: {root}", flush=True)
    assert not pids("tor.exe") and not pids("neroshopd.exe")
    app = unpack(root)
    profile = root / "profile"; profile.mkdir()
    tordir = profile / "neroshop" / "tor"
    torrc, log = tordir / "torrc", tordir / "data" / "tor.log"
    # 1) let neroshopd write its own torrc while tor.exe cannot reach the network
    rule = ["netsh", "advfirewall", "firewall"]
    subprocess.run(rule + ["add", "rule", "name=x2block", "dir=out", "action=block", f"program={app}\\tor\\tor.exe"], check=True, capture_output=True)
    with open(root / "d0.out", "wb") as out:
        d = start(app, profile, out)
        check(bool(wait(lambda: pids("tor.exe"), 20)), "offline: tor.exe started by neroshopd")
        time.sleep(3)
        check(bool(pids("tor.exe")), "offline: tor.exe still running after 3 s")
        d.kill(); d.wait()
    for p in pids("tor.exe"): subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True)  # the one started just above
    subprocess.run(rule + ["delete", "rule", "name=x2block"], check=True, capture_output=True)
    check(torrc.exists(), "torrc written by neroshopd")
    if fails:
        print(read(root / "d0.out")[-3000:]); print(read(log)[-3000:]); return fails
    with open(torrc, "ab") as f:
        f.write("".join(f"\nMapAddress {s} 127.0.0.1" for s in SEEDS).encode() + b"\n")
    log.unlink(missing_ok=True)
    # 2) the real run
    with open(root / "d.out", "wb") as out:
        d = start(app, profile, out)
        check(bool(wait(lambda: pids("tor.exe"), 20)), "tor.exe running")
        t = time.time()
        check(bool(wait(lambda: "Bootstrapped 100%" in read(log), 120)), f"Bootstrapped 100% ({time.time() - t:.0f} s)")
        for s in SEEDS:
            try: r = socks_reply(s)
            except OSError as e: r = repr(e)
            check(r not in (0, None), f"seed {s[:8]} is not reachable through this tor (socks reply {r})")
        time.sleep(20)
        check(d.poll() is None and bool(pids("tor.exe")), "neroshopd and tor.exe still running 20 s later")
        # normal exit: what happens when the GUI closes its connection
        c = socket.create_connection(("127.0.0.1", 50880), 5); time.sleep(2); c.close()
        try: code = d.wait(60)
        except subprocess.TimeoutExpired: code = None; d.kill(); d.wait()
        check(code == 0, f"neroshopd exited by itself after the client disconnected (code {code})")
        check(bool(wait(lambda: not pids("tor.exe"), 10)), "no tor.exe left")
    for p in pids("tor.exe"): subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True)
    text = read(root / "d.out")
    for want in ("Using Tor binary", "Bootstrapped 100%", "Tor stopped"):
        check(want in text, f"neroshopd output has '{want}'")
    for l in text.splitlines():
        if any(k in l for k in ("TorManager", "Bootstrapped 100", "SIGINT", "Join", "join", "seed", "[run]")): print("    |", l[:200])
    if fails: print(text[-3000:]); print(read(log)[-3000:])
    return fails

sys.stdout.reconfigure(encoding="utf-8")
bad = 0
for i in (1, 2, 3):
    bad += bool(run(f"run {i}", pathlib.Path(f"D:/clean{i}")))
print(f"RESULT: {3 - bad}/3 runs passed")
for label, path in (("extra: spaces", "D:/with space/a b"), ("extra: non-ASCII", "D:/é 测试")):
    f = run(label, pathlib.Path(path))
    print(f"EXTRA {label}: {'passed' if not f else 'failed ' + str(f)}")
    for p in pids("neroshopd.exe") + pids("tor.exe"): subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True)
sys.exit(1 if bad else 0)
