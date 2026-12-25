import os, subprocess, pathlib, zipfile, sys
zipfile.ZipFile("new/neroshop-windows-x86_64.zip").extractall("D:/z")
tor = "D:/z/neroshop/tor/tor.exe"
BASE = "SocksPort 127.0.0.1:9052\nCookieAuthentication 1\nLog notice stdout\nDataDirectory data\nLog notice file data/tor.log\nHiddenServiceDir hidden_service\nHiddenServicePort 50881 127.0.0.1:50881\nDisableNetwork 1\n"
def go(label, d, args, stdin=None):
    try:
        p = subprocess.run([tor] + args, cwd=d, capture_output=True, input=stdin, timeout=12)
        print(label, "EXIT", p.returncode, p.stdout.decode("utf-8", "replace")[-900:])
    except subprocess.TimeoutExpired as e:
        print(label, "STILL RUNNING", (e.stdout or b"").decode("utf-8", "replace")[-900:])
    print("   hostname written:", (d / "hidden_service" / "hostname").exists(), sorted(x.name for x in d.iterdir()))
import shutil
for name in ("plain", "é 测试"):
    for label, args, stdin in (("file", ["-f", "torrc"], None), ("stdin", ["-f", "-"], BASE.encode())):
        d = pathlib.Path("D:/d") / f"{name}-{label}"
        shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
        (d / "torrc").write_text(BASE)
        print("=====", name, label, flush=True)
        go(label, d, args, stdin)
# neroshopd itself, profile with characters outside the code page
r = pathlib.Path("D:/n 测试"); r.mkdir(exist_ok=True)
env = dict(os.environ, LOCALAPPDATA=str(r), PATH=r"C:\Windows\system32;C:\Windows")
with open("D:/n.out", "wb") as out:
    p = subprocess.Popen(["D:/z/neroshop/neroshopd.exe", "--tor"], env=env, cwd="D:/z/neroshop", stdout=out, stderr=subprocess.STDOUT)
    try: print("neroshopd EXIT", p.wait(90))
    except subprocess.TimeoutExpired: print("neroshopd STILL RUNNING"); p.kill()
print(pathlib.Path("D:/n.out").read_bytes().decode("utf-8", "replace")[-2000:])
print(list((r / "neroshop").rglob("*"))[:20])
