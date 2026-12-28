"""python3 live.py {before|after}-{reconnect|slow|money} /content/apps OUT   (root, throw-away Linux machine).

Real windows of seller and buyer, each in its own network namespace with its own neroshopd, a stand-in for Tor, and two
real monerod (regtest) A and B that only know each other. Monero RPC goes over a veth pair per person, everything else
over unix sockets, so delay, loss and drops on the veth only hit the Monero node connection."""
import pathlib, sys, urllib.request, statistics
HERE = pathlib.Path(__file__).resolve().parent
exec(compile((HERE / 'lablib.py').read_text(), 'lablib', 'exec'))
NAME = MODE; BUILD, SUITE = NAME.split('-'); NODEIP = '10.199.0.1'; XMR = 10**12
R.update(variant=BUILD, suite=SUITE, sha=(APP / BUILD / f'sha-{BUILD}.txt').read_text().strip(), facts={}, errors={}, trials=[])
def fact(k, v): R['facts'][k] = v; say('FACT', k, json.dumps(v, default=str)[:700]); save()
def sh(c, check=True): return sp.run(c, shell=True, check=check, capture_output=True, text=True).stdout
def ms(): return int(time.time() * 1000)

# --- two real nodes
sh(f'ip link add dum0 type dummy && ip addr add {NODEIP}/32 dev dum0 && ip link set dum0 up && iptables -P FORWARD DROP')
def rpc(port, path, body=None, timeout=60):
    r = urllib.request.urlopen(urllib.request.Request(f'http://{NODEIP if port != 18090 else "127.0.0.1"}:{port}/{path}',
        data=json.dumps(body or {}).encode(), headers={'Content-Type': 'application/json'}), timeout=timeout)
    return json.loads(r.read())
def jrpc(port, method, params=None, timeout=600):
    r = rpc(port, 'json_rpc', {'jsonrpc': '2.0', 'id': '0', 'method': method, 'params': params or {}}, timeout)
    need('error' not in r, f'{method}: {r.get("error")}'); return r['result']

class Node:
    def __init__(s, name, port, p2p, peer): s.name, s.port, s.p2p, s.peer, s.p = name, port, p2p, peer, None
    def start(s):
        s.p = start([APP / 'monerod', '--regtest', '--fixed-difficulty', '1', '--non-interactive', '--no-igd', '--no-zmq', '--hide-my-port',
            '--data-dir', f'/tmp/chain-{s.name}', '--p2p-bind-ip', '127.0.0.1', '--p2p-bind-port', s.p2p, '--add-exclusive-node', f'127.0.0.1:{s.peer}', '--allow-local-ip',
            '--rpc-bind-ip', NODEIP, '--rpc-bind-port', s.port, '--confirm-external-bind', '--disable-dns-checkpoints', '--check-updates', 'disabled',
            '--log-file', OUT / f'monerod-{s.name}.log'], f'monerod-{s.name}.out')
        def ok():
            need(s.p.poll() is None, f'monerod {s.name} exited')
            try: return jrpc(s.port, 'get_info', timeout=5)
            except OSError: return None
        until(ok, 120, f'monerod {s.name} does not answer', 0.2)
    def stop(s): stop(s.p, 60)
    def height(s): return jrpc(s.port, 'get_info')['height']
A = Node('A', 18081, 18180, 28180); B = Node('B', 28081, 28180, 18180)

def level():
    until(lambda: A.height() == B.height(), 120, 'A and B do not agree on the height', 0.3)
def mine(n, node=None):
    node = node or A
    while n > 0:
        jrpc(node.port, 'generateblocks', {'amount_of_blocks': min(n, 10), 'wallet_address': MINER}); n -= 10

# --- wallet tool for funding and for reading the result (the official monero-wallet-rpc)
def wallet_tool():
    pathlib.Path('/tmp/wr').mkdir(exist_ok=True)
    start([APP / 'monero-wallet-rpc', '--wallet-dir', '/tmp/wr', '--daemon-address', f'{NODEIP}:18081', '--trusted-daemon', '--allow-mismatched-daemon-version',
           '--disable-rpc-login', '--rpc-bind-port', '18090', '--log-file', OUT / 'wallet-rpc.log'], 'wallet-rpc.out')
    def ok():
        try: return jrpc(18090, 'get_version', timeout=5)
        except OSError: return None
    until(ok, 60, 'wallet-rpc does not answer')
def wallet(name, seed=None, height=0):
    try: jrpc(18090, 'close_wallet')
    except Exception: pass
    if (pathlib.Path('/tmp/wr') / f'{name}.keys').exists(): jrpc(18090, 'open_wallet', {'filename': name, 'password': ''})
    else: jrpc(18090, 'restore_deterministic_wallet', {'filename': name, 'password': '', 'seed': seed, 'restore_height': height, 'language': 'English'})
    jrpc(18090, 'set_daemon', {'address': f'{NODEIP}:18081', 'trusted': True}); jrpc(18090, 'refresh', {'start_height': height})
def make_miner():
    global MINER
    jrpc(18090, 'create_wallet', {'filename': 'first', 'password': '', 'language': 'English'})
    seed = jrpc(18090, 'query_key', {'key_type': 'mnemonic'})['key']
    wallet('miner', seed); MINER = jrpc(18090, 'get_address')['address']; mine(130); level(); wallet('miner')

# --- people
class P(Person):
    def netup(s, i):
        s.i = i; v = f'v-{s.name}'; m = f'm-{s.name}'
        sh(f'ip link add {v} type veth peer name {m} && ip link set {m} netns {s.name} && ip addr add 10.200.{i}.1/30 dev {v} && ip link set {v} up')
        sh(f'ip -n {s.name} addr add 10.200.{i}.2/30 dev {m} && ip -n {s.name} link set {m} up && ip -n {s.name} route add {NODEIP}/32 via 10.200.{i}.1')
    def ev(s, expr):
        r = s.ask('eval', expr=expr, id='walletButton'); need(r.get('ok'), f'eval {expr}: {r}'); return r.get('value')
    def escrows(s): return json.loads(s.ev('JSON.stringify(User.getEscrows())'))
    def shot(s, what):
        time.sleep(1); name = f'{NAME}-{s.name}-{what}.png'
        if any(re.match(r'\d+\.   [a-z]+$', t) or t == 'I saved it' for t in s.texts()): say('not taking', name, ': seed words on screen'); return
        s.grab(OUT / 'shots' / name); say('shot', name)
    def reveal(s, **q):
        nth = q.get('nth', 0)
        for _ in range(8):
            f = s.wait(**q)[nth]
            if f['whole'] and f['shown']: return f
            s.ask('eval', expr='(function(){var a=[],p=parent; while(p){ if(p.contentY!==undefined && p.contentHeight>p.height) a.unshift(p); p=p.parent} for(var i=0;i<a.length;i++){var q=a[i]; var d=mapToItem(q,0,0).y-q.height/2; q.contentY=Math.max(q.originY||0,Math.min(q.contentY+d,(q.originY||0)+q.contentHeight-q.height))} return a.length})()', **{**q, 'nth': nth}); time.sleep(0.6)
        raise RuntimeError(f'cannot scroll to {q}: {s.wait(**q)[nth]}')
    def connect(s, node):
        s.ev(f'Wallet.nodeConnect("{NODEIP}", "{node.port}")')
    def orders(s):
        s.click(id='ordersButton'); time.sleep(4)
    def reopen(s, node):
        """a new window: nothing kept in memory; log in from the seed, connect the node, open Orders"""
        if not s.ipc: s.holder()
        s.close_window(); time.sleep(1); s.open(); s.login(); s.ask('resize', w=1100, h=1000); time.sleep(1)
        s.connect(node); time.sleep(2); s.orders()
    def lines(s):
        return [t for t in s.texts() if re.search('escrow|Escrow|ship|Ship|sync|node|Releas|releas|Paid|Settled|Refund|refund|Send |Wait|Check |confirm|Confirm', t)]

SHIP = 'Payment is in escrow. You can ship the order.'
def shippable(): return SHIP in seller.texts()
def watch(cond, sec, step=0.4):
    began = time.time()
    while time.time() - began < sec:
        if cond(): return round(time.time() - began, 1)
        time.sleep(step)
    return None

def syncs(since, until_=None, who='seller'):
    """escrow polls and rebinds that the seller's program logged in a time window (from the test-only log lines)"""
    until_ = until_ or ms(); log = (OUT / f'{who}-gui.log').read_text(errors='replace')
    s = [(int(t), int(d), r) for t, d, r in re.findall(r'\[sync\] (\d+) (\d+) (ok|fail)', log) if since <= int(t) <= until_]
    b = [int(t) for t in re.findall(r'\[rebind\] (\d+)', log) if since <= int(t) <= until_]
    ok = [d for _, d, r in s if r == 'ok']; bad = [d for _, d, r in s if r == 'fail']
    f = lambda v: {'n': len(v), 'median_ms': int(statistics.median(v)), 'max_ms': max(v)} if v else {'n': 0}
    return {'seconds': round((until_ - since) / 1000, 1), 'ok': f(ok), 'fail': f(bad), 'rebinds': len(b)}

def setup():
    global seed, seller, buyer
    A.start(); B.start(); wallet_tool(); make_miner()
    seed = P('seed'); make_onion(seed); seed.variant = BUILD; seed.start_daemon(); say('seed runs')
    seller = P('seller', ':11', '1100x1000'); buyer = P('buyer', ':12', '1100x1000'); seller.netup(1); buyer.netup(2)
    for p in (seller, buyer):
        people.append(p); p.variant = BUILD
        (p.cfg / 'settings.json').write_text('{"experimental_escrow": true}')
        p.up(login=False); p.register(); p.ask('resize', w=1100, h=1000)

def order_flow(pay):
    """listing, order, escrow setup, deposit of `pay` piconero from the buyer's wallet"""
    for p in (seller, buyer): p.reopen(A)
    seller.option = 'Multisig'; seller.sell('Twobox', [photo(100_000, (60, 120, 60), 'Twobox')]); say('listed')
    buyer.reopen(A);
    buyer.type('Twobox', id='searchField'); buyer.ask('click', id='searchButton')
    until(lambda: any('(Results: 1)' in t for t in buyer.texts()) and any('Twobox' in t for t in buyer.texts()), 120, 'no search result'); time.sleep(3)
    if not buyer.ask('click', id='productImage', nth=0).get('ok'): buyer.click(text='Twobox')
    buyer.wait(60, text='Add to cart'); time.sleep(1); buyer.click(text='Add to cart'); time.sleep(4)
    buyer.click(id='cartButton'); time.sleep(3); buyer.click(text='checkout'); time.sleep(10)
    buyer.click(text='I accept that the money can be locked forever'); time.sleep(1)
    buyer.click(text='Place order'); time.sleep(20); say('ordered')
    buyer.orders(); buyer.click(sec=120, text='Open escrow (experimental)'); buyer.click(text='Yes, do it'); say('escrow offered')
    def refreshing(p, text, sec):
        def seen():
            if p.find(text=text): return True
            p.click(text='Refresh'); time.sleep(5); return False
        until(seen, sec, f'{p.name}: no {text}: {p.lines()}', 3)
    seller.orders(); refreshing(seller, 'Accept', 300); seller.click(text='Accept'); seller.click(text='Yes, do it'); say('accepted')
    until(lambda: any(e.get('address') for e in buyer.escrows()) and any(e.get('address') for e in seller.escrows()), 600, f'no escrow address: {buyer.lines()} {seller.lines()}', 3)
    addr = buyer.escrows()[0]['address']; need(addr == seller.escrows()[0]['address'], 'different addresses'); say('common address')
    for p in (buyer, seller):
        label = until(lambda: next((t for t in ('Back up to see the address', 'Back up') if p.find(text=t)), None), 120, f'{p.name}: no backup button', 2)
        p.click(text=label); p.wait(60, text='I saved it'); time.sleep(2)
        for attempt in range(6):
            if 'I saved it' not in p.texts(): break
            r = p.ask('click', text='I saved it'); say(p.name, 'saved-it click', attempt, r); time.sleep(2)
        need('I saved it' not in p.texts(), f'{p.name}: the backup dialog stays open'); say(p.name, 'backed up')
    wallet('buyer', buyer.words, 1)
    until(lambda: (jrpc(18090, 'refresh'), jrpc(18090, 'get_balance'))[1]['unlocked_balance'] >= 0, 30, 'refresh')
    buyer_address = jrpc(18090, 'get_address')['address']
    wallet('miner'); jrpc(18090, 'transfer', {'destinations': [{'address': buyer_address, 'amount': 3 * XMR}]}); mine(12); level()
    wallet('buyer')
    until(lambda: (jrpc(18090, 'refresh'), jrpc(18090, 'get_balance'))[1]['unlocked_balance'] >= pay, 120, 'buyer has no money', 2)
    paid = jrpc(18090, 'transfer', {'destinations': [{'address': addr, 'amount': pay}]}); say('deposit sent')
    R['deposit'] = {'amount_xmr': pay / XMR, 'buyer_fee_xmr': paid['fee'] / XMR, 'txid': paid['tx_hash']}
    mine(12); level()
    took = watch(shippable, 400, 1); need(took is not None, f'seller never sees the deposit: {seller.lines()}')
    fact('setup.funded_after_s', took)

# --- outages of the seller's node
def outage(kind, down, click, label, node_back=None):
    """node A goes away for `down` seconds; then it is back (or the seller picks B). Returns what the page did."""
    until(shippable, 400, f'not shippable before {label}: {seller.lines()}', 1)
    time.sleep(15); t = {'label': label, 'kind': kind, 'down_s': down, 'refresh_clicked': click}; t0 = ms()
    if kind == 'stop': A.stop()
    elif kind == 'freeze': os.killpg(A.p.pid, signal.SIGSTOP)
    elif kind == 'blackhole': sh('iptables -I INPUT -i v-seller -j DROP')
    cut = time.time()
    t['withdrawn_after_s'] = watch(lambda: not shippable(), min(down, 330))
    t['page_while_down'] = seller.lines()[:6]
    st = seller.escrows()[0]; t['snapshot_while_down'] = {k: st.get(k) for k in ('state', 'error', 'phase', 'hint', 'notice')}
    if label == 'auto-1': seller.shot('1-offline')
    if kind == 'stop': mine(2, B)
    time.sleep(max(0, down - (time.time() - cut)))
    t['shippable_while_down'] = shippable()
    if kind == 'stop': A.start()
    elif kind == 'freeze': os.killpg(A.p.pid, signal.SIGCONT)
    elif kind == 'blackhole': sh('iptables -D INPUT -i v-seller -j DROP')
    if kind == 'stop': level()
    back = time.time(); t1 = ms()
    if click: seller.click(text='Refresh'); t['clicked_after_s'] = round(time.time() - back, 1)
    got = watch(shippable, 330)
    t['recovered_after_s'] = None if got is None else round(time.time() - back, 1)
    t['while_down'] = syncs(t0, t1); t['after_back'] = syncs(t1)
    if got is None:
        t['page_stuck'] = seller.lines()[:6]; seller.shot(f'STUCK-{label}')
        began = time.time(); seller.reopen(A); again = watch(shippable, 330)
        t['after_app_restart_s'] = None if again is None else round(time.time() - began, 1)
    elif label == 'auto-1': seller.shot('2-recovered')
    R['trials'].append(t); fact(label, t)

def switch_to_b(click, label):
    until(shippable, 400, f'not shippable before {label}: {seller.lines()}', 1)
    time.sleep(15); t = {'label': label, 'kind': 'switch', 'refresh_clicked': click}; t0 = ms(); A.stop()
    t['withdrawn_after_s'] = watch(lambda: not shippable(), 200)
    mine(2, B); time.sleep(45)
    began = time.time(); t1 = ms(); seller.connect(B)
    if click: seller.click(text='Refresh')
    got = watch(shippable, 330)
    t['recovered_after_s'] = None if got is None else round(time.time() - began, 1)
    t['while_down'] = syncs(t0, t1); t['after_switch'] = syncs(t1)
    if got is None: t['page_stuck'] = seller.lines()[:6]; seller.shot(f'STUCK-{label}')
    A.start(); level(); seller.connect(A); time.sleep(20)
    R['trials'].append(t); fact(label, t)

def cold_open(click, label):
    """A is already down when the seller opens the existing order"""
    A.stop(); mine(2, B)
    began = time.time(); t0 = ms(); seller.reopen(A)
    time.sleep(50); t = {'label': label, 'kind': 'cold_open', 'refresh_clicked': click, 'shippable_while_down': shippable(), 'page_while_down': seller.lines()[:6]}
    st = seller.escrows(); t['snapshot_while_down'] = {k: st[0].get(k) for k in ('state', 'error', 'phase', 'hint')} if st else None
    seller.shot(f'3-{label}-node-down')
    A.start(); level(); back = time.time(); t1 = ms()
    if click: seller.click(text='Refresh')
    got = watch(shippable, 330)
    t['recovered_after_s'] = None if got is None else round(time.time() - back, 1)
    t['while_down'] = syncs(t0, t1); t['after_back'] = syncs(t1)
    if got is None:
        t['page_stuck'] = seller.lines()[:6]; seller.shot(f'STUCK-{label}')
        began = time.time(); seller.reopen(A); again = watch(shippable, 330)
        t['after_app_restart_s'] = None if again is None else round(time.time() - began, 1)
    R['trials'].append(t); fact(label, t)

def healthy(label, sec, blocks_every=20):
    t0 = ms(); end = time.time() + sec; bad = 0; samples = 0
    while time.time() < end:
        mine(1); level()
        for _ in range(blocks_every):
            samples += 1; bad += not shippable(); time.sleep(1)
    fact(label, {**syncs(t0), 'samples': samples, 'samples_not_shippable': bad})

def netem(spec):
    for c in ('tc qdisc replace dev v-seller root netem ' + spec, 'ip netns exec seller tc qdisc replace dev m-seller root netem ' + spec): sh(c)

# --- what the page says, sampled; only changes are kept
def state_of(p):
    t = p.texts()
    if SHIP in t: return 'ship'
    for x in t:
        if x.startswith('Waiting for the') and 'Do not pay or ship yet' in x: return 'waiting'
    for x in t:
        if x.startswith(('Processing your request', 'Release payment only', 'A refund is in progress', 'Releasing the money', 'Settled', 'Paid out', 'Check the escrow', 'Review the payout', 'Refunding', 'Wait for the refund')): return x[:70]
    return 'other: ' + ' / '.join(p.lines()[:2])[:120]
class Timeline:
    def __init__(s, p): s.p, s.t0, s.changes, s.n, s.count = p, time.time(), [], 0, {}
    def sample(s):
        v = state_of(s.p); s.n += 1; s.count[v] = s.count.get(v, 0) + 1
        if not s.changes or s.changes[-1][1] != v: s.changes.append([round(time.time() - s.t0, 1), v])
        return v
    def run(s, sec, step=0.5):
        end = time.time() + sec
        while time.time() < end: s.sample(); time.sleep(step)
    def now(s): return round(time.time() - s.t0, 1)

def fault(kind, on):
    if kind == 'stop': os.killpg(A.p.pid, signal.SIGSTOP if on else signal.SIGCONT)
    else: sh(f'iptables -{"I" if on else "D"} INPUT -i v-seller -j DROP')

def freeze_suite(kind):
    import random
    def one(i):
        until(shippable, 600, f'not shippable before trial {i}: {seller.lines()}', 1); time.sleep(random.uniform(10, 30))
        t0 = ms(); tl = Timeline(seller); tl.sample(); fault(kind, True)
        try: tl.run(240)
        finally: fault(kind, False)
        off = tl.now(); t1 = ms()
        began = time.time()
        while time.time() - began < 420:
            if tl.sample() == 'ship': break
            time.sleep(0.3)
        back = tl.now() if tl.changes[-1][1] == 'ship' else None
        tl.run(90)
        if back is not None: back = next(t for t, v in tl.changes if t >= off and v == 'ship') if any(t >= off and v == 'ship' for t, v in tl.changes) else 'never left'
        gone = next((t for t, v in tl.changes if v != 'ship'), None)
        t = {'label': f'{kind}-{i}', 'fault_s': off, 'withdrawn_after_s': gone,
             'back_after_thaw_s': None if back is None else (back if isinstance(back, str) else round(back - off, 1)),
             'ship_shown_again_while_faulty': any(v == 'ship' and gone is not None and gone < at < off for at, v in tl.changes),
             'changes': tl.changes, 'during': syncs(t0, t1), 'after': syncs(t1)}
        R['trials'].append(t); fact(t['label'], t)
    for i in (1, 2, 3):
        step(f'{kind}-{i}', lambda: one(i))
        if i == 1: step('shots', lambda: freeze_shots(kind))

def freeze_shots(kind):
    until(shippable, 600, 'not shippable', 1); seller.shot('1-before-fault'); fault(kind, True)
    try: time.sleep(130); seller.shot('2-130s-into-fault')
    finally: fault(kind, False)
    until(shippable, 420, 'no recovery', 2); seller.shot('3-recovered')

def slow_suite(tag, spec, sec):
    netem(spec); fact(f'{tag}.netem', spec + ' (each direction)')
    def go():
        until(shippable, 600, f'not shippable: {seller.lines()}', 1)
        t0 = ms(); tl = Timeline(seller); end = time.time() + sec; mined = 0
        while time.time() < end:
            if time.time() - tl.t0 > 60 * mined: mine(1); level(); mined += 1
            tl.sample(); time.sleep(1)
        log = (OUT / 'seller-gui.log').read_text(errors='replace')
        d = [int(x) for at, x, r in re.findall(r'\[sync\] (\d+) (\d+) (ok|fail)', log) if int(at) >= t0]
        fact(f'{tag}.healthy', {'seconds': tl.now(), 'blocks_mined': mined, 'samples': tl.n, 'by_state': tl.count, 'changes': tl.changes,
                               'syncs': syncs(t0), 'sync_ms': d})
        seller.shot(f'{tag}-end')
    step(f'{tag}.healthy', go)

def click_dialog(p, label):
    p.click(text=label); p.wait(20, text='Yes, do it'); time.sleep(0.5)

def buttons_suite(kind):
    """refund: the seller clicks. release: the buyer clicks. Node A is frozen (SIGSTOP) around the clicks."""
    p = seller if kind == 'refund' else buyer; label = 'Refund buyer' if kind == 'refund' else 'Approve release'
    ready = lambda: bool(p.find(text=label)) and not p.find(text='Yes, do it')
    def dialog_open_while_it_stalls():
        until(ready, 600, f'no {label}: {p.lines()}', 1); time.sleep(8); t0 = ms(); tl = Timeline(p); fault('stop', True)
        try:
            click_dialog(p, label); closed = None
            while tl.now() < 140:
                tl.sample()
                if closed is None and not p.find(text='Yes, do it'): closed = tl.now()
                time.sleep(0.5)
            message = [x for x in p.texts() if 'order changed' in x]
            p.shot('1-dialog-after-140s')
            if p.find(text='Yes, do it'): p.click(text='Go back')
            refresh_clicks = 0
            for _ in range(8): p.click(text='Refresh'); refresh_clicks += 1; time.sleep(1)
            tl.sample()
        finally: fault('stop', False)
        t1 = ms(); tl.run(60)
        e = p.escrows()[0]
        fact('dialog', {'dialog_closed_by_itself_after_s': closed, 'message': message, 'refresh_clicks_while_frozen': refresh_clicks,
                        'changes': tl.changes, 'during': syncs(t0, t1, p.name), 'after_thaw_60s': syncs(t1, None, p.name),
                        'after': {k: e.get(k) for k in ('phase', 'hint', 'pending', 'error', 'actions', 'finished')}})
    def confirm_while_frozen():
        until(ready, 600, f'no {label}: {p.lines()}', 1); time.sleep(25); t0 = ms(); tl = Timeline(p); fault('stop', True)
        seen_errors = []
        try:
            time.sleep(12); click_dialog(p, label); p.click(text='Yes, do it'); tl.sample(); clicked_at = tl.now()
            while tl.now() < 160:
                tl.sample(); time.sleep(0.5)
            e = p.escrows()[0]
            frozen = {k: e.get(k) for k in ('phase', 'hint', 'pending', 'error', 'actions', 'state')}
            p.shot('2-confirmed-still-frozen')
        finally: fault('stop', False)
        off = tl.now(); began = time.time(); again = 0; last_mine = 0
        while time.time() - began < 900:
            tl.sample(); es = seller.escrows() + buyer.escrows()
            for x in es:
                if x.get('error') and x['error'] not in seen_errors: seen_errors.append(x['error'])
            for t in p.lines():
                if ('nothing was' in t or 'try again' in t.lower()) and t not in seen_errors: seen_errors.append(t)
            if all(x.get('finished') for x in es): break
            # a lost click: the button is offered again, nothing is pending and nothing has started
            mine_e = p.escrows()[0]
            if time.time() - began > 90 and again == 0 and ready() and not mine_e.get('pending') and mine_e.get('phase') == 'funded':
                p.shot('3-offered-again'); click_dialog(p, label); p.click(text='Yes, do it'); again += 1
            if time.time() - last_mine > 12: mine(2); level(); last_mine = time.time()
            time.sleep(2)
        fact('confirm', {'clicked_at_s': clicked_at, 'thawed_at_s': off, 'while_frozen': frozen, 'errors_seen': seen_errors,
                         'had_to_click_again': again, 'finished': all(x.get('finished') for x in seller.escrows() + buyer.escrows()), 'changes': tl.changes,
                         'seller_page': seller.lines()[:4], 'buyer_page': buyer.lines()[:4]})
        p.shot('4-end'); mine(12); level()
        who, q = ('buyer', buyer) if kind == 'refund' else ('seller', seller)
        wallet(who, q.words, 1); jrpc(18090, 'refresh')
        inc = jrpc(18090, 'get_transfers', {'in': True, 'account_index': 0}).get('in', [])
        out = [{'amount_xmr': x['amount'] / XMR, 'fee_xmr': x['fee'] / XMR, 'txid': x['txid']} for x in inc if x['amount'] < XMR]
        fact('payouts_received', {'who': who, 'escrow_payouts': out, 'count': len(out)})
    step('dialog', dialog_open_while_it_stalls)
    step('confirm', confirm_while_frozen)

def money_suite():
    def release():
        until(lambda: buyer.find(text='Approve release'), 400, f'no release button: {buyer.lines()}', 2)
        seller.shot('4-funded'); buyer.shot('4-funded')
        buyer.click(text='Approve release'); fact('release.question', [t for t in buyer.texts() if 'Release' in t and 'XMR' in t]); buyer.click(text='Yes, do it')
        began = time.time()
        def done():
            e = seller.escrows() + buyer.escrows()
            if all(x.get('finished') for x in e): return True
            mine(2); level(); return False
        until(done, 900, f'payout never finished: {buyer.lines()} {seller.lines()}', 8)
        fact('release.finished_after_s', round(time.time() - began, 1)); fact('release.pages', {'seller': seller.lines()[:6], 'buyer': buyer.lines()[:6]})
        seller.shot('6-settled'); buyer.shot('6-settled'); mine(12); level()
        dep = R['deposit']['txid']; out = {}
        for who, p in (('seller', seller), ('buyer', buyer)):
            wallet(who, p.words, 1); jrpc(18090, 'refresh')
            t = jrpc(18090, 'get_transfers', {'in': True, 'out': True, 'account_index': 0})
            out[who] = {'in': [{'amount_xmr': x['amount'] / XMR, 'amounts': [a / XMR for a in x.get('amounts', [])], 'fee_xmr': x['fee'] / XMR, 'txid': x['txid']} for x in t.get('in', [])],
                        'balance_xmr': jrpc(18090, 'get_balance')['balance'] / XMR}
        payout = [x for x in out['seller']['in']]
        need(len(payout) == 1, f'seller has {len(payout)} incoming transfers')
        txid = payout[0]['txid']; back = [x for x in out['buyer']['in'] if x['txid'] == txid]
        fact('money.wallets', out)
        fact('money.result', {'order_xmr': 0.5, 'deposit_xmr': R['deposit']['amount_xmr'], 'payout_txid': txid, 'network_fee_xmr': payout[0]['fee_xmr'],
            'seller_received_xmr': payout[0]['amount_xmr'], 'buyer_received_in_same_tx_xmr': back[0]['amount_xmr'] if back else 0,
            'sum_xmr': round(payout[0]['amount_xmr'] + (back[0]['amount_xmr'] if back else 0) + payout[0]['fee_xmr'], 12)})
    step('release', release)

def phase_suite():
    """Node A comes back right after a failed poll, so the next scheduled poll is a full interval away."""
    import random
    def seller_syncs(): return [(int(t), r) for t, r in re.findall(r'\[sync\] (\d+) \d+ (ok|fail)', (OUT / 'seller-gui.log').read_text(errors='replace'))]
    def one(label, click):
        until(shippable, 300, f'not shippable before {label}', 1); time.sleep(random.uniform(8, 27))
        A.stop(); gone = watch(lambda: not shippable(), 100); mine(2, B); time.sleep(random.uniform(20, 55))
        n = len(seller_syncs()); until(lambda: len(seller_syncs()) > n, 100, 'no poll while down', 0.2); failed_at = seller_syncs()[-1][0]
        A.start(); up = ms(); level(); synced = ms(); time.sleep(1); clicked = None
        if click: seller.click(text='Refresh'); clicked = ms()
        got = watch(shippable, 300, 0.2); shown = ms(); polls = [(t, r) for t, r in seller_syncs() if t > up]
        t = {'label': label, 'refresh_clicked': click, 'withdrawn_after_s': gone, 'shown_after_node_up_s': None if got is None else (shown - up) / 1000,
             'shown_after_click_s': None if clicked is None or got is None else (shown - clicked) / 1000,
             'node_up_to_synced_s': (synced - up) / 1000, 'last_failed_poll_before_up_s': (up - failed_at) / 1000,
             'polls_after_up': [[(x - up) / 1000, r] for x, r in polls][:8]}
        R['trials'].append(t); fact(label, t)
    for i in range(1, 8):
        step(f'auto-{i}', lambda: one(f'auto-{i}', False))
        step(f'refresh-{i}', lambda: one(f'refresh-{i}', True))

def step(name, f):
    say('===', name)
    try: f(); say('DONE', name)
    except Exception as e:
        R['errors'][name] = str(e)[:900]; say('ERROR', name, str(e)[:900]); traceback.print_exc()
        for p in people:
            try:
                if p.app: p.shot(f'ERROR-{name}'); say(p.name, 'screen', [t[:90] for t in p.texts() if not re.match(r'\d+\.   ', t)][:40])
            except Exception as x: say('no screen', x)
        sh('iptables -F INPUT', False)
        if A.p.poll() is not None: A.start()
        else: os.killpg(A.p.pid, signal.SIGCONT)
    save()

people = []; MINER = None
try:
    setup()
    order_flow(XMR // 2)
    {'freeze_stop': lambda: freeze_suite('stop'), 'freeze_drop': lambda: freeze_suite('drop'),
     'slow': lambda: slow_suite('slow', 'delay 600ms 150ms loss 3% rate 512kbit', 720),
     'vslow': lambda: slow_suite('very-slow', 'delay 2000ms 500ms loss 8% rate 128kbit', 1500),
     'refund': lambda: buttons_suite('refund'), 'release': lambda: buttons_suite('release'),
     'money': money_suite, 'phase': phase_suite}[SUITE]()
except BaseException as e:
    R['errors']['setup'] = str(e)[:900]; say('setup failed', str(e)[:900]); traceback.print_exc()
    for p in people:
        try:
            p.shot('ERROR-setup'); say(p.name, 'screen', [t[:90] for t in p.texts() if not re.match(r'\d+\.   ', t)][:40])
        except Exception as x: say('no screen', x)
finally:
    for p in reversed(running):
        try: stop(p, 5)
        except Exception: pass
    for p in people + ([seed] if 'seed' in globals() else []):
        for f in p.home.glob('**/keys/*.key'): f.unlink()
    for f in OUT.glob('*.log'):
        data = f.read_text(errors='replace')
        for p in people:
            if p.words: data = data.replace(p.words, '[seed]')
        f.write_text(data)
    save()
    for k, v in R['facts'].items(): print('RESULT', NAME, k, json.dumps(v, default=str))
    print('ERRORS', NAME, json.dumps(R['errors']))
    sys.exit(1 if R['errors'] else 0)
