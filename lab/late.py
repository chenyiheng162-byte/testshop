#!/usr/bin/env python3
"""LAB ONLY: what happens when a reply takes longer than the 5 s ping timeout? Same fake SAM bridge as tests/known_peers_test.py.
Usage: late.py PATH/known_peers_test.py PATH/neroshopd (inside the same unshare as that test)"""
import importlib.util, pathlib, sys, tempfile, threading, time
spec = importlib.util.spec_from_file_location('kpt', sys.argv[1]); t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)
t.EXE = sys.argv[2]

class Bridge(t.Bridge):
    def send(self, peer, message): threading.Timer(getattr(peer, 'delay', 0), t.Bridge.send, (self, peer, message)).start()

results = []
def check(what, ok, detail=''): results.append(ok); print('ok  ' if ok else 'FAIL', what, detail, flush=True)
bob = t.Peer('bob'); seed = t.Peer('seed', t.SEED, knows=[(bob.address, t.PORT)]); Bridge([seed, bob])
with tempfile.TemporaryDirectory() as directory:
    work = pathlib.Path(directory); data = t.data_dir(work)
    def run(seconds):
        seed.pings.clear(); node = t.Daemon(work); found = node.finds(bob, seconds)
        time.sleep(max(0, seconds - (time.time() - node.start))); node.stop(); return node, found

    node, found = run(15)
    check('seed replies at once: bob found and saved', found is not None and (bob.address,) in t.rows(data), f'{found} s')
    seed.delay = 4.5; node, found = run(30)
    check('seed replies after 4.5 s: join through the seed works', found is not None and 'failed to ping bootstrap node' not in node.text(), f'{found} s, {len(seed.pings)} seed pings')
    seed.delay = 5.5; node, found = run(90)
    check('seed replies after 5.5 s: bob found from the list, seed not tried again in 90 s', found is not None and len(seed.pings) == 1 and 'failed to ping bootstrap node' in node.text(), f'{found} s, {len(seed.pings)} seed pings')
    bob.delay = 5.5; node, found = run(60)
    check('seed and bob both after 5.5 s: not connected, bob stays in the list', found is None and (bob.address,) in t.rows(data), f'{len(seed.pings)} seed pings')
print(f'{sum(results)} of {len(results)} passed'); sys.exit(0 if all(results) else 1)
