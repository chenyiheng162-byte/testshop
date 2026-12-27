#!/usr/bin/env python3
"""One escrow order over the REAL I2P network, with real Monero wallets on a private regtest chain.

Seed node, buyer, seller and arbiter each have their own network namespace, i2pd router and neroshopd --network=i2p (SAM
bridge). The three people also run escrow_tor_party (the escrow part of the GUI; it does not know which network is used).
They only reach each other through I2P destinations with the default tunnel length; monerod is reached over the local
bridge. Nothing talks to the public neroshop seed: its address in the program is replaced by our own.
Adapted from tests/escrow_tor/lab.py.

Usage (root, Linux, throw-away machine): lab.py SCENARIO BIN_DIR OUT_DIR
SCENARIO: hello           everybody joins, publishes a user record and finds the records of the others; no order
          release_2of2 release_2of3 dispute_2of3 refund_2of2   nothing goes wrong
          restart_seller  the seller closes neroshop, back after 180 s (GUI and daemon; the router is a service and stays up)
The last one is a release of a 2-of-3 order. The trouble starts when both see the deposit, and the buyer clicks
release right after that. SIMULATED: a block every BLOCK seconds instead of 120, clicks without thinking time."""
import base64, datetime, hashlib, json, os, pathlib, pty, re, signal, sqlite3, subprocess as sp, sys, threading, time, traceback, uuid

SCENARIO, BIN, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
ROOT, BLOCK, AMOUNT = pathlib.Path('/tmp/nodes'), 10, 1234567890123
PEOPLE = ['buyer', 'seller', 'arbiter']
KIND = {'dispute_2of3': 'dispute', 'refund_2of2': 'refund'}.get(SCENARIO, 'release')
THREE = not SCENARIO.endswith('2of2')
OUTAGE = {'restart_seller': 180}.get(SCENARIO, 0)
SIDES = PEOPLE if THREE else PEOPLE[:2]
CERTS = next((p for p in ('/usr/share/i2pd/certificates', '/var/lib/i2pd/certificates') if os.path.isdir(p)), '')
GATEWAY, RPC = '172.17.0.1', 28081
URI = f'http://{GATEWAY}:{RPC}'
ENV = {**os.environ, 'LD_LIBRARY_PATH': str(BIN)}
I2P = re.compile(rb'[a-z2-7]{52}\.b32\.i2p'); ANSI = re.compile(r'\x1b\[[0-9;]*m')
R = {'scenario': SCENARIO, 'block_seconds': BLOCK}; T = {}

def say(*a): print(datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)
def run(*c): return sp.run([str(x) for x in c], capture_output=True, text=True)
def until(f, sec, step=0.5):
    end = time.time() + sec
    while True:
        r = f()
        if r: return r
        if time.time() > end: return None
        time.sleep(step)
def need(ok, what):
    if not ok: raise RuntimeError(what)
    return ok

class Program:
    """A program that answers with @@ lines"""
    def __init__(s, name, cmd, on_event=None):
        s.name, s.on_event, s.replies, s.ready, s.cv = name, on_event, [], None, threading.Condition()
        s.lock = threading.Lock(); s.log = open(OUT / f'{name}.log', 'ab', buffering=0)
        s.p = sp.Popen([str(x) for x in cmd], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, env=ENV, start_new_session=True)
        threading.Thread(target=s.read, daemon=True).start()
    def read(s):
        for raw in s.p.stdout:
            line = raw.decode(errors='replace').rstrip()
            if not line: continue
            if not line.startswith('@@'): s.log.write((line[:600] + '\n').encode()); continue
            e = json.loads(line[2:])
            shown = {k: v for k, v in e.items() if k not in ('id', 'payout', 't', 'ref')}
            s.log.write((datetime.datetime.fromtimestamp(e['t'], datetime.timezone.utc).strftime('%H:%M:%S.%f')[:10] + ' @@' + json.dumps(shown) + '\n').encode())
            with s.cv:
                if e['ev'] == 'reply': s.replies.append(e)
                if e['ev'] in ('ready', 'died'): s.ready = e
                s.cv.notify_all()
            if s.on_event and e['ev'] not in ('reply', 'ready'): s.on_event(e)
    def wait_ready(s, sec):
        with s.cv: s.cv.wait_for(lambda: s.ready or s.p.poll() is not None, sec)
        return need(s.ready and s.ready['ev'] == 'ready' and s.ready, f'{s.name} did not start: {s.ready}')
    def ask(s, do, sec=900, **q):
        with s.lock:
            s.p.stdin.write((json.dumps({'do': do, **q}) + '\n').encode()); s.p.stdin.flush()
            with s.cv: got = s.cv.wait_for(lambda: s.replies or s.p.poll() is not None, sec)
            return need(got and s.replies, f'{s.name}: no answer to {do}').pop(0)
    def kill(s):
        try: os.killpg(s.p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        s.p.wait()

class Node:
    all = {}
    def __init__(s, name, seed=None):
        s.name, s.p, s.app, s.addr, s.snap, s.log_events, s.busy = name, None, None, None, {}, [], 0
        s.d = ROOT / name; (s.d / 'root').mkdir(parents=True); s.cfg = s.d / 'root/.config/neroshop'
        s.log = OUT / f'{name}-daemon.log'; s.log.touch(); s.mark = 0
        r = run('docker', 'run', '-d', '--name', name, 'alpine:3.20', 'sleep', '100000'); need(r.returncode == 0, r.stderr)
        s.pid = run('docker', 'inspect', '-f', '{{.State.Pid}}', name).stdout.strip()
        for c in (['OUTPUT', '-d'], ['INPUT', '-s']): run(*s.ns('iptables', '-A', *c, GATEWAY, '-j', 'ACCEPT'))   # counts the wallet traffic
        if seed: s.use(seed)
        Node.all[name] = s
    def ns(s, *c): return ['nsenter', '-t', s.pid, '-n', *[str(x) for x in c]]
    def home(s, cmd): return s.ns('unshare', '-m', 'sh', '-c', f'mount --bind {s.d} /home && cd /home && exec {cmd}')
    def use(s, seed):
        b, n = I2P.subn(seed.encode(), (BIN / 'neroshopd').read_bytes()); need(n >= 1, 'no seed address in the program')
        (s.d / 'neroshopd').write_bytes(b); (s.d / 'neroshopd').chmod(0o755)
    def start_router(s):
        d = s.d / 'i2pd'; d.mkdir(); (d / 'i2pd.conf').touch(); (d / 'tunnels.conf').touch(); (s.d / 'resolv.conf').write_text('nameserver 1.1.1.1\nnameserver 8.8.8.8\n')
        s.router_started = time.time()
        cmd = f'mount --bind {s.d}/resolv.conf /etc/resolv.conf && exec i2pd --datadir={d} --certsdir={CERTS} --conf={d}/i2pd.conf --tunconf={d}/tunnels.conf --log=file --logfile={OUT}/{s.name}-i2pd.log ' \
              '--loglevel=warn --upnp.enabled=false --notransit --http.enabled=true --http.address=127.0.0.1 --http.port=7070 --httpproxy.enabled=false --socksproxy.enabled=false ' \
              '--sam.enabled=true --sam.address=127.0.0.1 --sam.port=7656 --sam.portudp=7655'
        s.router = sp.Popen(s.ns('unshare', '-m', 'sh', '-c', cmd), stdout=open(OUT / f'{s.name}-i2pd.out', 'ab'), stderr=sp.STDOUT, start_new_session=True)
    def router_state(s):
        """what the web console of i2pd says"""
        t = re.sub(r'<[^>]+>', ' ', run(*s.ns('curl', '-s', '-m', '5', '--noproxy', '*', 'http://127.0.0.1:7070/')).stdout)
        g = lambda p: (re.search(p, t) or [None, None])[1]
        return dict(up=round(time.time() - s.router_started), status=g(r'Network status:\s*([^\n]{0,40})'), success=g(r'Tunnel creation success rate:\s*(\d+)'), routers=g(r'Routers:\s*(\d+)'), floodfills=g(r'Floodfills:\s*(\d+)'))
    def router_ready(s, sec):
        """enough routers known, and tunnels are really being built"""
        def ok():
            need(s.router.poll() is None, f'I2P: the router of {s.name} exited: {(OUT / (s.name + "-i2pd.out")).read_text()[-500:]}')
            q = s.router_state(); return q if int(q['routers'] or 0) >= 60 and int(q['success'] or 0) >= 15 and q['up'] >= 120 else None
        q = until(ok, sec, 5); say(s.name, 'router', 'ready:' if q else 'NOT ready:', q or s.router_state())
        return need(q, f'I2P: the router of {s.name} got no working tunnels')
    def make_key(s):
        """asks the router for a destination, so that the address of the seed is known before the programs are patched"""
        code = "import socket\nf=socket.create_connection(('127.0.0.1',7656),20).makefile('rw')\nfor c in ('HELLO VERSION MIN=3.1 MAX=3.3','DEST GENERATE SIGNATURE_TYPE=7'):\n f.write(c+'\\n'); f.flush(); r=f.readline()\nprint(r)"
        q = run(*s.ns('python3', '-c', code)); f = dict(x.split('=', 1) for x in q.stdout.split() if '=' in x); need('PRIV' in f, 'SAM: no key: ' + q.stderr[-300:])
        (s.d / 'i2p.key').write_text(f['PRIV'])
        raw = base64.b64decode(f['PUB'] + '=' * (-len(f['PUB']) % 4), altchars=b'-~')
        return base64.b32encode(hashlib.sha256(raw).digest()).decode().lower().rstrip('=') + '.b32.i2p'
    def start(s):
        s.mark = s.log.stat().st_size
        m, f = pty.openpty()   # a terminal, or stdout is buffered in 4 KB blocks
        s.p = sp.Popen(s.home('./neroshopd --network=i2p'), stdout=f, stderr=sp.STDOUT, env=ENV, start_new_session=True)
        os.close(f); threading.Thread(target=s.copy, args=(m,), daemon=True).start()
        a = until(lambda: re.search(r'Address: (\S+\.b32\.i2p)', s.text()) or s.p.poll() is not None, 600)
        need(a and a is not True, f'I2P: {s.name} has no address: {s.text()[-600:]}'); s.addr = a.group(1)
    def copy(s, m):
        buf = b''
        with open(s.log, 'ab', buffering=0) as o:
            while True:
                try: b = os.read(m, 65536)
                except OSError: break
                if not b: break
                *lines, buf = (buf + b).split(b'\n')
                stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S.%f')[:10].encode()
                for l in lines: o.write(stamp + b' ' + re.sub(rb'[A-Za-z0-9~+/=-]{300,}', lambda x: x.group(0)[:12] + b'...', l.rstrip(b'\r')) + b'\n')
        os.close(m)
    def text(s):
        with open(s.log, 'rb') as f: f.seek(s.mark); return ANSI.sub('', f.read().decode(errors='replace'))
    def knows(s, o): return f'{o.addr} added to routing table' in ANSI.sub('', s.log.read_text(errors='replace'))
    def open_app(s):
        s.app = Program(s.name, s.home(f'{BIN}/escrow_tor_party party {URI} /home/party'), s.event)
        return s.app.wait_ready(240)
    def close(s):
        """like closing the GUI: the daemon notices, republishes and exits"""
        if s.app: s.app.kill(); s.app = None
        elif s.p and s.p.poll() is None: s.p.send_signal(signal.SIGINT)
        if s.p:
            try: s.p.wait(60)
            except sp.TimeoutExpired: say(s.name, 'daemon did not exit within 60 s, killed'); R.setdefault('did_not_exit', []).append(s.name)
            try: os.killpg(s.p.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            s.p.wait()
    def alive(s): need(s.router.poll() is None, f'I2P: the router of {s.name} exited'); need(s.p.poll() is None, f'CRASH: the daemon of the {s.name} exited with {s.p.returncode}: {s.text()[-500:]}'); need(not s.app or s.app.p.poll() is None, f'CRASH: the program of the {s.name} exited')
    def event(s, e):
        s.log_events.append(e)
        if e['ev'] == 'snap':
            old, s.snap = s.snap, e
            if (old.get('stage'), old.get('phase'), old.get('error')) != (e['stage'], e['phase'], e['error']):
                say(f"{s.name:8}", e['stage'], e['phase'] or '-', '|', e['state'][:90], '|', e['error'][:120])
            if e['click_error'] and e['click_error'] != old.get('click_error'):
                say(f"{s.name:8} click refused:", e['click_error'][:200]); R.setdefault('click_errors', []).append([s.name, round(e['t'] - T.get('order', e['t']), 1), e['click_error'][:200]])
        if e['ev'] == 'paid': s.spent = e['spent']
    def traffic(s):
        dev = [l.split() for l in run(*s.ns('cat', '/proc/net/dev')).stdout.splitlines() if 'eth0' in l][0]
        wallet = sum(int(l.split()[1]) for c in ('OUTPUT', 'INPUT') for l in run(*s.ns('iptables', '-nvxL', c)).stdout.splitlines() if GATEWAY in l)
        return int(dev[1]) + int(dev[9]), wallet
    def click(s, button, **q):
        """clicks again every 10 s if it was refused, like somebody who really wants it"""
        if time.time() < s.busy or s.snap.get('pending'): return
        s.busy = time.time() + 10
        if s.app.ask('click', button=button, order=s.snap.get('ref') or ORDER, **q).get('ok'):
            T.setdefault('click_' + button, time.time()); say(f'{s.name:8} clicks', button)

class Monerod:
    def __init__(s): s.p = None; s.lock = threading.Lock(); s.mining = False
    def start(s):
        s.p = sp.Popen([str(BIN / 'monerod'), '--regtest', '--keep-fakechain', '--offline', '--fixed-difficulty', '1', '--non-interactive', '--no-igd', '--no-zmq', '--data-dir', '/tmp/chain',
            '--rpc-bind-ip', GATEWAY, '--confirm-external-bind', '--rpc-bind-port', str(RPC), '--p2p-bind-ip', '127.0.0.1', '--log-file', str(OUT / 'monerod.log')], stdout=open(OUT / 'monerod.out', 'ab'), stderr=sp.STDOUT, start_new_session=True)
        need(until(lambda: run('curl', '-fs', '--noproxy', '*', URI + '/get_height').returncode == 0, 60), 'monerod did not start')
    def stop(s): s.p.terminate(); s.p.wait(60)
    def mine_forever(s, bank):
        def loop():
            while s.mining:
                with s.lock: bank.ask('mine', blocks=1)
                time.sleep(BLOCK)
        s.mining = True; threading.Thread(target=loop, daemon=True).start()

def reached(people, *phases): return all(Node.all[p].snap.get('phase') in phases for p in people)

def play(node, bank, who):
    """the lab clicks what the person would click next"""
    b, s, a = (Node.all[p] for p in PEOPLE)
    terms = dict(seller=who['seller']['id'], amount=AMOUNT, arbiter=who['arbiter']['id'], fee_address=who['arbiter']['payout'], two_of_three=THREE)
    T['order'] = time.time(); refused = R['order_refused'] = []
    while True:   # "Try again in a minute": the buyer orders again every 20 s, for 10 minutes. The time counts from the first attempt
        r = b.app.ask('order', order=ORDER, seller=terms['seller'], amount=AMOUNT, two_of_three=THREE)
        if 'could not be read just now' not in str(r.get('error')) or time.time() > T['order'] + 600: break
        refused.append(round(time.time() - T['order'], 1)); say('order refused:', r['error']); time.sleep(20)
    need(not r.get('error') and r.get('amount') == AMOUNT, f'order: {r}'); say('order record published:', r)
    R['order_put'] = [r['ok'], r['tries']]
    paid = trouble = False; limit = time.time() + 3600 + OUTAGE
    thread = None
    while time.time() < limit:
        need('error' not in R, R.get('error'))
        for n in Node.all.values():
            if not (SCENARIO == 'restart_seller' and n is s and thread and thread.is_alive()): n.p and n.alive()
            if n.snap.get('alarm'): raise RuntimeError(f"ALARM {n.name}: {n.snap['alarm']} {n.snap['notice']}")
        if not b.snap: b.click('offer', **terms)
        for n in (s, a):
            if n.app and n.snap.get('stage') == 'offered': T.setdefault(f'offer_at_{n.name}', time.time()); n.click('accept')
        if not paid and hasattr(b, 'spent'): paid = True; T['paid'] = time.time(); node.mine_forever(bank)   # the address is gone by now
        if not paid and b.snap.get('address'): T.setdefault('address', time.time()); b.click('pay', amount=AMOUNT)
        if 'funded' not in T and paid and reached(['buyer', 'seller'], 'funded'):
            T['funded'] = time.time(); say('both see the deposit')
            if OUTAGE: thread = threading.Thread(target=disaster, args=(node,), daemon=True); thread.start(); time.sleep(3)
        if 'funded' in T:
            if KIND == 'release' and b.snap.get('phase') == 'funded': b.click('release')
            if KIND == 'refund' and s.snap.get('phase') == 'funded': s.click('refund')
            if KIND == 'dispute':
                if b.snap.get('phase') == 'funded': b.click('dispute')
                if a.snap.get('phase') == 'disputed': a.click('buyer_wins')
            for n in (b, s):
                if n.app and n.snap.get('confirm'): n.click('confirm')
        for n in (Node.all[p] for p in SIDES):
            if n.snap.get('phase') == 'settled': T.setdefault('settled_' + n.name, n.snap['t'])
            if n.snap.get('finished'): T.setdefault('finished_' + n.name, time.time())
        if all('finished_' + p in T for p in SIDES) and not (thread and thread.is_alive()): return
        time.sleep(0.5)
    raise RuntimeError('TIMEOUT: ' + '; '.join(f"{p}: {Node.all[p].snap.get('stage')} {Node.all[p].snap.get('phase')} {Node.all[p].snap.get('state')} {Node.all[p].snap.get('error')}" for p in SIDES))

def disaster(node):
    try:
        b, s = Node.all['buyer'], Node.all['seller']
        T['trouble'] = time.time(); say('TROUBLE starts:', SCENARIO)
        if SCENARIO == 'restart_seller':
            s.close(); s.snap = {}; time.sleep(OUTAGE)
            T['over'] = time.time(); s.start(); s.open_app(); need(not s.app.ask('start', arbiter=WHO['arbiter']['id'], fee_address=WHO['arbiter']['payout']).get('error'), 'start')
        T.setdefault('over', time.time()); say('TROUBLE is over')
    except Exception as e: R['error'] = 'LAB: ' + repr(e); traceback.print_exc()

def summary():
    if SCENARIO == 'hello': return
    def gap(a, b): return round(T[b] - T[a], 1) if a in T and b in T else None
    act = {'release': 'click_release', 'refund': 'click_refund', 'dispute': 'click_dispute'}[KIND]
    winner = 'seller' if KIND == 'release' else 'buyer'
    m = dict(records_known=T.get('records'), offer_at_seller=gap('order', 'offer_at_seller'), order_to_address=gap('order', 'address'), paid_to_funded=gap('paid', 'funded'),
             action_to_winner_settled=gap(act, 'settled_' + winner), action_to_all_finished=max([gap(act, 'finished_' + p) or 0 for p in SIDES]) if all('finished_' + p in T for p in SIDES) else None)
    if KIND == 'dispute': m['dispute_to_ruling_click'], m['ruling_to_winner_settled'] = gap(act, 'click_buyer_wins'), gap('click_buyer_wins', 'settled_buyer')
    if 'over' in T:
        hit = Node.all['seller']
        after = [e for e in hit.log_events if e['ev'] == 'dht' and e['ok'] and e['t'] - e['s'] >= T['over']]
        m.update(outage=gap('trouble', 'over'), over_to_first_good_request=after and round(after[0]['t'] - T['over'], 1) or None,
                 over_to_winner_settled=gap('over', 'settled_' + winner), over_to_all_finished=max([gap('over', 'finished_' + p) or 0 for p in SIDES]) if all('finished_' + p in T for p in SIDES) else None)
    R['seconds'] = m; R['requests'] = {}
    for p in SIDES:
        q = [e for e in Node.all[p].log_events if e['ev'] == 'dht' and e['t'] >= T.get('order', 0)]
        R['requests'][p] = {}
        for op in ('put', 'get'):
            x = [e for e in q if e['op'] == op]; good = sorted(e['s'] for e in x if e['ok'])
            R['requests'][p][op] = dict(n=len(x), ok=len(good), records=len({e['key'] for e in x}), bytes=sum(e['bytes'] for e in x), median_ok_s=good[len(good) // 2] if good else None, slowest_s=max([e['s'] for e in x], default=None))

def main():
    global WHO, ORDER
    need(run('docker', 'pull', '-q', 'alpine:3.20').returncode == 0, 'docker pull')
    ORDER = str(uuid.uuid4()); t0 = time.time()
    node = Monerod(); node.start(); bank = Program('bank', [BIN / 'escrow_tor_party', 'bank', URI, '/tmp/bank'])
    seed = Node('seed'); others = [Node(p) for p in PEOPLE]; everybody = [seed] + others
    for n in everybody: n.start_router()
    until(lambda: all(n.router_state()['routers'] for n in everybody), 120, 2)
    bad = []
    def wait(n):
        try: n.router_ready(1200); R.setdefault('router_ready', {})[n.name] = round(time.time() - n.router_started)
        except Exception as e: bad.append(str(e))
    jobs = [threading.Thread(target=wait, args=(n,)) for n in everybody]; [j.start() for j in jobs]; [j.join() for j in jobs]; need(not bad, '; '.join(bad))
    address = seed.make_key(); [n.use(address) for n in everybody]
    t1 = time.time(); seed.start(); need(seed.addr == address, f'seed address: {seed.addr} {address}'); R['seed_session'] = round(time.time() - t1); say('seed session after', R['seed_session'], 's')
    people = others; problems = []
    def join(n):
        try:
            for attempt in range(1, 3):
                n.start()
                if until(lambda: seed.knows(n) or n.p.poll() is not None, 900) and seed.knows(n): R.setdefault('join', {})[n.name] = [attempt, round(time.time() - t0)]; return
                n.p.send_signal(signal.SIGINT); time.sleep(5); n.close(); time.sleep(10)
            problems.append(f'JOIN: the {n.name} never reached the seed node')
        except Exception as e: problems.append(repr(e))
    jobs = [threading.Thread(target=join, args=(n,)) for n in people]; [j.start() for j in jobs]; [j.join() for j in jobs]
    need(not problems, '; '.join(problems)); say('all joined', R['join'])
    WHO = {n.name: n.open_app() for n in people}
    T0 = time.time()
    for n in people: say(n.name, 'user record:', {k: v for k, v in n.app.ask('register').items() if k != 't'})
    wanted = {('buyer', 'seller'), ('seller', 'buyer'), ('seller', 'arbiter'), ('buyer', 'arbiter')}
    def records():
        for a, b in list(wanted):
            if Node.all[a].app.ask('knows', id=WHO[b]['id']).get('ok'): wanted.discard((a, b)); say(a, 'has the user record of the', b)
        return not wanted
    if not until(records, 600, 3):
        say('missing user records:', wanted, 'publishing again'); R['records_twice'] = True
        for n in people: n.app.ask('register')
        need(until(records, 900, 3), f'RECORDS: missing {wanted}')
    T['records'] = round(time.time() - T0, 1)
    for n in everybody: say(n.name, 'router', n.router_state())
    if SCENARIO == 'hello': R['records_seconds'] = T['records']; R['result'] = 'PASS'; return
    bank.wait_ready(300); r = bank.ask('fund', address=WHO['buyer']['id'], amount=2 * AMOUNT); need('error' not in r, f'bank: {r}')
    before = {n.name: n.app.ask('balance') for n in people}
    need(before['buyer'].get('balance') == 4 * AMOUNT and before['seller'].get('balance') == 0, f'balances: {before}')
    for n in people: need(not n.app.ask('start', arbiter=WHO['arbiter']['id'], fee_address=WHO['arbiter']['payout']).get('error'), 'start')
    used = {n.name: n.traffic() for n in people}
    play(node, bank, WHO)
    R['traffic'] = {n.name: dict(i2p_bytes=(t[0] - used[n.name][0]) - (t[1] - used[n.name][1]), wallet_bytes=t[1] - used[n.name][1]) for n in people for t in [n.traffic()]}
    # who got what, to the piconero
    node.mining = False; time.sleep(1)
    with node.lock: need('error' not in bank.ask('mine', blocks=11), 'mine')
    fee = AMOUNT // 200 if THREE else 0   # 0.5% of every 2-of-3 order
    for n in people: n.app.ask('stop')
    got = {n.name: n.app.ask('balance')['balance'] for n in people}
    gain = {'buyer': got['buyer'] - (before['buyer']['balance'] - Node.all['buyer'].spent), 'seller': got['seller'], 'arbiter': got['arbiter']}
    winner = 'seller' if KIND == 'release' else 'buyer'; network_fee = AMOUNT - fee - gain[winner]
    R['network_fee'] = network_fee
    need(0 < network_fee <= 5000000000 and gain['arbiter'] == fee and gain['buyer' if winner == 'seller' else 'seller'] == 0, f'WRONG MONEY: {gain}')
    R['result'] = 'PASS'

if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True); ROOT.mkdir(parents=True, exist_ok=True)
    try: main()
    except BaseException as e: R['result'] = 'FAIL'; R['error'] = R.get('error') or str(e)[:1500]; say('ERROR', R['error']); traceback.print_exc()
    finally:
        R['routers_at_the_end'] = {k: n.router_state() for k, n in Node.all.items() if hasattr(n, 'router_started')}
        try: summary()
        except Exception: traceback.print_exc()
        R['times'] = {k: round(v - T['order'], 1) for k, v in T.items() if 'order' in T and k != 'records'}
        for p in PEOPLE:
            if p in Node.all: (OUT / f'{p}-events.jsonl').write_text('\n'.join(json.dumps({k: v for k, v in e.items() if k != 'ref'}) for e in Node.all[p].log_events))
        (OUT / 'result.json').write_text(json.dumps(R, indent=1)); print('RESULT', json.dumps(R), flush=True)
        os._exit(0 if R.get('result') == 'PASS' else 1)   # the machine is thrown away, nothing has to be closed
