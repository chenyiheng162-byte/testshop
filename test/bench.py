#!/usr/bin/env python3
"""bench.py <daemon> <client> [scenario...]   Simulated network: 20 listings, fixed random seed, delays 0.2-8 s, lost replies, errors."""
import pathlib, random, subprocess, sys, tempfile, time
def listing(r, dead, notfound):
    out = []
    for _ in range(r.choice([1, 2, 2, 3])):
        x = r.random()
        out.append("0 -" if x < dead else f"{r.randint(200, 2000)} e" if x < dead + notfound else f"{int(200 * 40 ** (r.random() ** 2))} v")
    return " ".join(out)
def make(name):
    r = random.Random(7)
    if name == "good": return [f"key{i:02} {r.randint(200, 1500)} v" for i in range(20)]
    if name == "typical": return [f"key{i:02} " + listing(r, .25, .1) for i in range(20)]
    if name == "bad": return [f"key{i:02} " + listing(r, .55, .1) for i in range(20)]
    if name == "local": return [f"key{i:02} 0 L" if i % 2 else f"key{i:02} " + listing(r, .25, .1) for i in range(20)]
for name in sys.argv[3:] or ["good", "typical", "bad", "local"]:
    f = pathlib.Path(tempfile.mkdtemp()) / name; f.write_text("\n".join(make(name)) + "\n")
    d = subprocess.Popen([sys.argv[1], str(f)], stdout=subprocess.PIPE, text=True); time.sleep(.5)
    print(f"[{name}]", subprocess.run([sys.argv[2], str(f)], stdout=subprocess.PIPE, text=True, timeout=290).stdout.strip())
    try: print("   ", d.communicate(timeout=60)[0].strip(), flush=True)
    except subprocess.TimeoutExpired: d.kill(); print("    daemon had to be killed", flush=True)
