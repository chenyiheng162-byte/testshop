import os, shutil, subprocess, sys, time, zipfile, pathlib
WIN = os.environ["SystemRoot"]
def tor_alive():
    return "tor.exe" in subprocess.run(["tasklist", "/FI", "IMAGENAME eq tor.exe", "/NH"], capture_output=True, text=True).stdout
for label, app_root, prof in [("ascii app, ascii profile", "D:/a1", "D:/p1"), ("ascii app, accented profile", "D:/a2", "D:/pé"),
        ("ascii app, CJK profile", "D:/a3", "D:/p测试"), ("accented app, ascii profile", "D:/é4", "D:/p4"), ("CJK app, ascii profile", "D:/测试5", "D:/p5")]:
    zipfile.ZipFile("neroshop-windows-x86_64.zip").extractall(app_root); os.makedirs(prof, exist_ok=True)
    app = pathlib.Path(app_root) / "neroshop"
    subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", f"name=b{app_root[-1]}", "dir=out", "action=block", f"program={app}\\tor\\tor.exe"], capture_output=True)
    with open("d.out", "wb") as o:
        d = subprocess.Popen([str(app / "neroshopd.exe"), "--tor"], cwd=app, stdout=o, stderr=o,
                             env=dict(os.environ, LOCALAPPDATA=prof, PATH=f"{WIN}\\system32;{WIN}"))
        time.sleep(8); ok = tor_alive(); d.kill(); d.wait()
    print(f"RESULT {label}: tor.exe {'running' if ok else 'NOT running'} after 8 s", flush=True)
    subprocess.run(["taskkill", "/F", "/IM", "tor.exe"], capture_output=True)  # disposable runner: only tor started above
    time.sleep(1)
