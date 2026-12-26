"""neroshopd --network=i2p against a fake SAM bridge on 127.0.0.1 (no I2P router, nothing leaves the machine except
neroshopd's own startup). The bridge either closes the control connection on EOF (as routers do) or keeps it open.
Then an IPC client connects and disconnects, which makes neroshopd exit. Measured: does it exit, and how fast."""
import base64, os, pathlib, shutil, socket, struct, subprocess, sys, threading, time, zipfile
ROOT = pathlib.Path("D:/sam"); WIN = os.environ.get("SystemRoot", r"C:\Windows")
def b64(b): return base64.b64encode(b).decode().replace('+', '-').replace('/', '~')
PUB = os.urandom(384) + bytes([5]) + struct.pack('>H', 4) + struct.pack('>HH', 7, 4)
PRIV = PUB + os.urandom(288)
KEEP = [True]; held = []; seen = []
def serve(c):
    f = c.makefile('rb')
    while True:
        try: line = f.readline()
        except OSError: line = b''
        if not line: break
        w = line.decode('utf-8', 'replace').split()
        if not w: continue
        seen.append(' '.join(w[:2]))
        if w[0] == 'HELLO': r = 'HELLO REPLY RESULT=OK VERSION=3.3'
        elif w[0] == 'DEST': r = f'DEST REPLY PUB={b64(PUB)} PRIV={b64(PRIV)}'
        elif w[0] == 'SESSION': r = f'SESSION STATUS RESULT=OK DESTINATION={b64(PRIV)}'
        elif w[0] == 'NAMING': r = 'NAMING REPLY RESULT=KEY_NOT_FOUND NAME=' + w[2].split('=', 1)[1]
        else: continue
        c.sendall((r + '\n').encode())
    seen.append('eof')
    if KEEP[0]: held.append(c)  # never close
    else: c.close()
srv = socket.socket(); srv.bind(('127.0.0.1', 7656)); srv.listen(64)
def accept():
    while True:
        c, _ = srv.accept(); threading.Thread(target=serve, args=(c,), daemon=True).start()
threading.Thread(target=accept, daemon=True).start()
bad = 0
shutil.rmtree(ROOT, ignore_errors=True); zipfile.ZipFile(sys.argv[1]).extractall(ROOT)
app = ROOT / "neroshop"
for keep in (False, True):
    for i in (1, 2, 3):
        KEEP[0] = keep; seen.clear()
        prof = ROOT / f"p{int(keep)}{i}"; prof.mkdir()
        out = ROOT / f"o{int(keep)}{i}.txt"
        env = dict(os.environ, LOCALAPPDATA=str(prof), PATH=f"{WIN}\\system32;{WIN}")
        with open(out, "wb") as f:
            d = subprocess.Popen([str(app / "neroshopd.exe"), "--network=i2p"], cwd=prof, env=env, stdout=f, stderr=subprocess.STDOUT)
        s = None
        for _ in range(240):
            time.sleep(1)
            if d.poll() is not None: break
            if 'SESSION CREATE' in seen:
                try: s = socket.create_connection(("127.0.0.1", 50880), 2); break
                except OSError: pass
        if s is None:
            print(f"keep={keep} run {i}: did not get to IPC, exit={d.poll()} seen={seen[:6]}"); print(out.read_text('utf-8', 'replace')[-1500:]); bad += 1
            d.kill(); d.wait(); continue
        time.sleep(3); s.close(); t = time.time()
        try: code = d.wait(400); print(f"RESULT keep_open={keep} run {i}: exit code {code} after {time.time()-t:.1f}s, bridge saw eof: {'eof' in seen}")
        except subprocess.TimeoutExpired:
            print(f"RESULT keep_open={keep} run {i}: still running after 400s"); print(out.read_text('utf-8', 'replace')[-1500:]); bad += 1; d.kill(); d.wait()
sys.exit(1 if bad else 0)
