# --- two real nodes
sh(f'(ip link add dum0 type dummy || ip link add dum0 type veth peer name dum1) && ip addr add {NODEIP}/32 dev dum0 && ip link set dum0 up && iptables -P FORWARD DROP')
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

