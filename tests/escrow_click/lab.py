#!/usr/bin/env python3
"""Clicks one whole order through two real neroshop windows: lab.py multisig|finalize|escrow|restart APP_DIR OUT_DIR (root, Linux, throw-away machine).

Buyer and seller each have their own network namespace, home directory, screen, neroshopd and neroshop. A third neroshopd
is the seed node. Wallets are real and live on a private monerod. All user steps are mouse clicks and key presses on the
visible controls (driver.cpp). After the order, monero-wallet-rpc restores both wallets by itself and has to agree.
SIMULATED: Tor (see ./tor), a block every BLOCK seconds, both people on one machine, no thinking time."""
import datetime, json, os, pathlib, pty, re, secrets, signal, socket, subprocess as sp, sys, threading, time, traceback, urllib.request

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name] # XDG_CONFIG_HOME of the build machine, for one
os.environ['LANG'] = 'C.UTF-8'
KIND, APP, OUT = sys.argv[1], pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, BLOCK = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), 6
SEED_ONION = 'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
PRICE, PRICE_XMR, UNIT = '0.5', 500000000000, 10**12
ITEM = 'Blue test mug'
R = {'order': KIND, 'steps': [], 'block_seconds': BLOCK}
running, shots = [], [0]
(OUT / 'shots').mkdir(parents=True, exist_ok=True); LOOP.mkdir(exist_ok=True)

def say(*a): print(datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)
def need(ok, what):
    if not ok: raise RuntimeError(what)
    return ok
def until(f, sec, what, step=1):
    end = time.time() + sec
    while True:
        r = f()
        if r: return r
        need(time.time() < end, 'timeout: ' + what); time.sleep(step)
def start(cmd, log, env=None, cwd=None):
    p = sp.Popen([str(c) for c in cmd], stdin=sp.DEVNULL, stdout=open(OUT / log, 'ab'), stderr=sp.STDOUT, env={**os.environ, **(env or {})}, cwd=cwd, start_new_session=True)
    running.append(p); return p
def stop(p, sec=20):
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
        try: p.wait(sec)
        except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()

def rpc(method, port=18081, path='json_rpc', **params):
    body = params if path != 'json_rpc' else {'jsonrpc': '2.0', 'id': '0', 'method': method, 'params': params}
    q = urllib.request.Request(f'http://127.0.0.1:{port}/{path}', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    r = json.load(urllib.request.urlopen(q, timeout=120))
    if path != 'json_rpc': return r
    need('error' not in r, f"{method}: {r.get('error')}"); return r['result']
mining = threading.Lock()
other = [] # address of a wallet that only gets the blocks nobody else needs
def mine(n, address=None):
    with mining: return rpc('generateblocks', amount_of_blocks=n, wallet_address=address or other[0], starting_nonce=0)
def keep_mining():
    while True:
        time.sleep(BLOCK)
        try: mine(1)
        except Exception as e: say('mining:', e)

class Person:
    def __init__(s, name, screen=None):
        s.name, s.screen, s.sock, s.app, s.daemon = name, screen, None, None, None
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        sp.run(['ip', 'netns', 'add', name], check=True); sp.run(['ip', '-n', name, 'link', 'set', 'lo', 'up'], check=True)
        if screen:
            start(['ip', 'netns', 'exec', name, sys.executable, HERE / 'relay.py', 'tcp:18081', f'unix:{LOOP}/monerod'], 'relay.log')
            start(['Xvfb', screen, '-screen', '0', '1100x800x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text(json.dumps({'experimental_escrow': True}))
            # As if switched off in the settings: do not try the public nodes, connect() picks ours
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
    def cmd(s, *c): return ['ip', 'netns', 'exec', s.name, 'unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && cd /home/root && exec "$@"', 'sh', *c]
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(APP), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def start_daemon(s):
        m, f = pty.openpty(); log = OUT / f'{s.name}-daemon.log'; mark = log.stat().st_size if log.exists() else 0
        s.daemon = sp.Popen([str(c) for c in s.cmd(APP / 'neroshopd')], stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, env={**os.environ, **s.env()}, start_new_session=True)
        running.append(s.daemon); os.close(f)
        def copy():
            with open(log, 'ab', buffering=0) as o:
                while True:
                    try: b = os.read(m, 65536)
                    except OSError: return
                    if not b: return
                    o.write(re.sub(rb'[A-Za-z0-9~+/=-]{300,}', b'<long>', b))
        threading.Thread(target=copy, daemon=True).start()
        def text(): return log.read_bytes()[mark:].decode(errors='replace') if log.exists() else ''
        until(lambda: need(s.daemon.poll() is None, f'{s.name}: neroshopd exited: {text()[-800:]}') is not None and ('.onion' in text() and s.listens(50881)) or None, 90, f'{s.name}: no address')
        if s.screen: until(lambda: s.listens(50880), 90, f'{s.name}: neroshopd does not listen')
    def listens(s, port): return f'127.0.0.1:{port} ' in sp.run(['ip', 'netns', 'exec', s.name, 'ss', '-Hltn'], capture_output=True, text=True).stdout.replace('0.0.0.0:', '127.0.0.1:')
    def open(s):
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True)
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so', f'CLICK_SOCKET={path}', APP / 'neroshop'), f'{s.name}-gui.log',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
        def join():
            need(s.app.poll() is None, f'{s.name}: neroshop exited with {s.app.returncode}')
            try: s.sock = socket.socket(socket.AF_UNIX); s.sock.settimeout(240); s.sock.connect(str(path)); return True
            except OSError: return None
        until(join, 60, f'{s.name}: window did not open'); s.buf = b''
        s.wait(id='newUserButton')
    def close(s):
        """closes the window; neroshopd notices that and ends by itself"""
        s.sock.close(); stop(s.app)
        try: s.daemon.wait(60)
        except sp.TimeoutExpired: say(s.name, 'neroshopd still runs a minute after the window closed'); R.setdefault('daemon_stayed', []).append(s.name); stop(s.daemon)
    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return [f for f in s.ask('find', **q)['found']]
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 1))
    def wait(s, sec=60, enabled=False, **q): return until(lambda: [f for f in s.find(**q) if f['enabled'] or not enabled], sec, f'{s.name}: {q} not on the screen')
    def reveal(s, x=None, **q):
        """turns the wheel until the control can be reached"""
        for _ in range(60):
            f = s.wait(**q)[q.get('nth', 0)]
            if f['whole'] and f['shown']: # and stands still, a click on a list that still moves only stops it
                time.sleep(0.25); g = s.wait(**q)[q.get('nth', 0)]
                if g['y'] == f['y']: return g
                continue
            s.ask('wheel', x=x or 185, y=400, delta=-120 if f['y'] > 380 else 120, **q); time.sleep(0.15)
        raise RuntimeError(f'{s.name}: cannot scroll to {q}')
    def click(s, sec=60, **q):
        s.wait(sec, enabled=True, **q); s.reveal(**q); r = s.ask('click', **q)
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.4)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok') and r['length'] == len(value), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def shot(s, what):
        shots[0] += 1; name = f'{KIND}-{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.7)
        sp.run(['import', '-display', s.screen, '-window', 'root', str(OUT / 'shots' / name)], check=True, timeout=60)
        say(f'{s.name}: {what}'); R['steps'].append({'who': s.name, 'what': what, 'shot': name})
    def funds(s, tab=None):
        """the Funds page, which only opens once the wallet is connected (a few seconds after the login)"""
        def go():
            s.click(id='walletButton'); time.sleep(1)
            if s.find(has='wallet must be'): s.click(text='Close', type='Button'); time.sleep(3); return None
            return s.find(text='Receive', type='Button')
        until(go, 90, f'{s.name}: the Funds page does not open')
        if tab: s.click(text=tab, type='Button')
    # --- steps
    def restart_daemon(s):
        """neroshopd dies and comes back while the window stays open. A minute later: the system holds the port that long"""
        stop(s.daemon, 1); time.sleep(70); s.start_daemon(); say(s.name, 'neroshopd restarted'); R['daemon_restarted'] = s.name
    def register(s):
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name, id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField')
        s.shot('new-wallet'); s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words); need(len(words) == 25, f'{len(words)} seed words')
        s.click(id='walletPageNextButton'); s.type(s.name, id='optNameField'); s.shot('register')
        s.click(id='registerButton'); s.wait(90, id='walletButton'); time.sleep(3); s.shot('registered')
    def login(s):
        """by seed, from block 1: a wallet made on this day starts to look at a block that the short private chain does not have"""
        s.click(id='restoreFromSeedButton'); s.type(s.words, id='seedInput'); s.type('1', id='walletRestoreHeightField')
        s.click(id='loginButton'); s.wait(120, id='walletButton'); s.connect(); s.funds('Receive')
        s.address = until(lambda: s.find(id='primaryAddressField')[0]['text'], 30, 'no address'); s.shot('logged-in')
    def connect(s):
        """Settings, Network, custom node"""
        s.click(id='settingsButton'); s.click(text='Network', type='TabButton'); s.type('127.0.0.1', id='moneroNodeIPField'); s.type('18081', id='moneroNodePortField')
        s.shot('own-node'); s.click(id='remoteNodeConnectButton'); time.sleep(3); s.click(id='closeButton')
    def orders(s, look, sec, what, refresh=True):
        """stays on the orders page until look(texts) is true"""
        last = ['', 0]
        def check():
            if refresh and time.time() - last[1] > 15 and not s.find(text='Yes, do it'): s.click(text='Refresh', type='Button'); last[1] = time.time()
            t = s.texts(); now = ' / '.join(x for x in t if re.search(r'escrow|deposit|Paid|Releas|payout|Settled|wallet|ALARM|not |cannot', x) and 'experimental' not in x)[:400]
            if now != last[0]: last[0] = now; say(f'{s.name} sees:', now)
            return look(t)
        return until(check, sec, f'{s.name}: {what}', 2)
    def confirm(s): s.click(text='Yes, do it', type='Button')
    def pay(s, address, amount):
        s.funds('Send')
        s.type(address, id='addressField'); s.type(amount, id='amountField'); s.shot('transfer')
        s.click(id='sendButton'); time.sleep(1)
        if s.find(text='Please enter your wallet password'): # the wallet restored from the seed has none
            s.click(text='OK', type='Button')
        time.sleep(4); s.shot('transfer-sent')

def any_has(t, *words): return next((x for x in t if any(w in x for w in words)), None)

def sell(seller, option):
    seller.click(id='shopButton'); seller.click(text='Inventory', type='Button'); seller.click(id='addProductButton'); seller.wait(id='productNameField')
    seller.type(ITEM, id='productNameField'); seller.click(id='currencyBox'); time.sleep(1); seller.click(text='XMR')
    seller.type(PRICE, id='productPriceField'); seller.shot('new-item')
    for name in (option, 'Shipping'):
        if not seller.reveal(text=name, type='CheckBox')['checked']: seller.click(text=name, type='CheckBox')
        need(seller.find(text=name, type='CheckBox')[0]['checked'], name + ' is not checked')
    seller.shot('new-item-options')
    seller.type('One mug, blue. Test item.', id='productDescriptionEdit')
    seller.click(id='chooseFileButton'); time.sleep(2); seller.shot('choose-image')
    r = seller.ask('file', value='/home/root/mug.png'); need(r.get('ok'), f'file dialog: {r}'); time.sleep(2)
    seller.reveal(id='listProductButton'); seller.shot('new-item-image'); seller.click(id='listProductButton')
    until(lambda: not seller.find(id='productNameField'), 60, 'the item window did not close: ' + str(seller.texts())[:600]); time.sleep(2); seller.shot('listed')
def buy(buyer, option):
    def search():
        buyer.type(ITEM, id='searchField'); buyer.click(id='searchButton'); time.sleep(2)
        return [f for f in buyer.find(id='productImage') if f['shown']]
    until(search, 180, 'the buyer does not find the item', 5); buyer.shot('found')
    buyer.click(id='productImage'); buyer.wait(text='Add to cart'); time.sleep(1); buyer.shot('product'); buyer.click(text='Add to cart', type='Button')
    until(lambda: [f for f in buyer.find(id='cartButtonText') if f['text'] == '1'], 30, 'the cart is empty')
    buyer.click(id='cartButton', nth=0) if len(buyer.find(id='cartButton')) == 1 else buyer.click(id='cartButtonText')
    buyer.wait(text='checkout'); buyer.shot('cart'); buyer.click(text='checkout')
    radio = {'Multisig': 'Multisig, 2-of-2', 'Finalize': 'Finalize, pay', 'Escrow': 'Escrow, 2-of-3'}[option]
    buyer.click(120, has=radio, type='RadioButton'); buyer.click(id='riskAccepted') if option != 'Escrow' else None; buyer.shot('checkout')
    buyer.click(text='Place order', type='Button'); buyer.wait(120, has='Order placed.'); buyer.shot('order-placed')
    buyer.click(id='ordersButton')

def backup(p):
    """shows the address; the backup words are on the screen meanwhile, so no picture"""
    p.click(text='Back up to see the address', type='Button'); p.wait(id='backupText'); time.sleep(0.5); p.click(text='I saved it', type='Button'); p.shot('escrow-address')
def addresses(p): return [x for x in p.texts() if re.fullmatch(r'4[0-9A-Za-z]{94}', x)]

def multisig(buyer, seller, arbiter=None, restart=False):
    ask = lambda p: None if arbiter else p.confirm() # only 2-of-2 asks first
    seller.click(id='ordersButton')
    buyer.orders(lambda t: any_has(t, 'Open escrow'), 120, 'no order'); buyer.shot('order'); buyer.click(text='Open escrow (experimental)', type='Button'); buyer.shot('open-escrow'); ask(buyer)
    seller.orders(lambda t: 'Accept' in t, 300, 'no offer'); seller.shot('offer'); seller.click(text='Accept', type='Button'); seller.shot('accept'); ask(seller)
    if arbiter:
        arbiter.click(id='ordersButton'); arbiter.orders(lambda t: 'Accept' in t, 300, 'no offer'); arbiter.shot('offer')
        arbiter.click(text='Accept', type='Button'); arbiter.shot('accept')
    for p in (buyer, seller): p.orders(lambda t: 'Back up to see the address' in t, 600, 'no escrow address'); backup(p)
    a, b = addresses(buyer), addresses(seller); need(len(a) == 1 and a == b, f'different escrow addresses: {len(a)} {len(b)}'); R['same_address'] = True
    exact = until(lambda: any_has(buyer.texts(), 'Send exactly'), 60, 'no amount'); amount = re.search(r'exactly ([0-9.]+) XMR', exact)[1]; R['asked_for'] = amount
    buyer.pay(a[0], amount); buyer.click(id='ordersButton')
    seller.orders(lambda t: any_has(t, 'Paid into escrow'), 600, 'deposit not seen'); seller.shot('paid-into-escrow')
    buyer.orders(lambda t: any_has(t, 'Paid into escrow'), 300, 'deposit not seen'); buyer.shot('paid-into-escrow')
    if restart: buyer.restart_daemon()
    buyer.click(text='Approve release', type='Button', sec=120); buyer.shot('approve-release'); buyer.confirm()
    seller.orders(lambda t: any_has(t, 'Paid out', 'Settled'), 600, 'no payout'); seller.shot('paid-out')
    for p in (seller, buyer) + ((arbiter,) if arbiter else ()): p.orders(lambda t: any_has(t, 'Settled'), 600, 'not settled'); p.shot('settled')
def finalize(buyer, seller):
    t = buyer.orders(lambda t: any_has(t, 'Send exactly') and t, 120, 'no order'); buyer.shot('order')
    amount = re.search(r'exactly ([0-9.]+) XMR', any_has(t, 'Send exactly'))[1]; R['asked_for'] = amount
    a = addresses(buyer); need(a == [seller.address], 'the order does not name the main address of the seller')
    seller.click(id='ordersButton'); seller.orders(lambda t: any_has(t, 'The buyer sends'), 180, 'no sale'); seller.shot('sale')
    buyer.pay(a[0], amount)

def address_of(p):
    rpc('restore_deterministic_wallet', 18090, filename=f'{p.name}-{secrets.token_hex(4)}', password='', seed=p.words, restore_height=0, language='English')
    a = rpc('get_address', 18090)['address']; rpc('close_wallet', 18090); return a
def wallet(p):
    """what an independent wallet program finds on the chain for the same seed"""
    # the file is new each time, and deleted with the machine
    rpc('restore_deterministic_wallet', 18090, filename=f'{p.name}-{secrets.token_hex(4)}', password='', seed=p.words, restore_height=0, language='English')
    rpc('refresh', 18090); b = rpc('get_balance', 18090); t = rpc('get_transfers', 18090, **{'in': True, 'out': True, 'pool': True, 'pending': True})
    need(rpc('get_address', 18090)['address'] == p.address, 'other address'); rpc('close_wallet', 18090); return b, t

def main():
    start([APP / 'monerod', '--regtest', '--offline', '--fixed-difficulty', '1', '--non-interactive', '--no-igd', '--no-zmq', '--data-dir', '/srv/chain', '--rpc-bind-port', '18081', '--log-level', '0'], 'monerod.log')
    def up():
        try: return rpc('get_info')
        except OSError: return None
    until(up, 60, 'monerod'); start([sys.executable, HERE / 'relay.py', f'unix:{LOOP}/monerod', '127.0.0.1:18081'], 'relay.log')
    start([sys.executable, HERE / 'relay.py', f'unix:{LOOP}/api.coinmarketca-443', 'api.coinmarketcap.com:443'], 'relay.log')
    def ready():
        try: return rpc('get_version', 18090)
        except OSError: return None
    until(ready, 60, 'monero-wallet-rpc'); rpc('create_wallet', 18090, filename='other', password='', language='English')
    other.append(rpc('get_address', 18090)['address']); rpc('close_wallet', 18090); mine(100)
    seed = Person('seed'); d = seed.cfg / 'tor/hidden_service'; d.mkdir(parents=True, mode=0o700); (d / 'hostname').write_text(SEED_ONION + '\n'); seed.start_daemon(); say('seed node runs')
    buyer, seller = Person('buyer', ':11'), Person('seller', ':12'); both = (buyer, seller)
    arbiter = Person('arbiter', ':13') if KIND == 'escrow' else None
    if arbiter: both += (arbiter,)
    globals()['both'] = both
    sp.run(['convert', '-size', '400x300', 'xc:steelblue', '-fill', 'white', '-draw', 'circle 200,150 200,70', str(seller.home / 'root/mug.png')], check=True)
    for p in both: p.start_daemon(); p.open(); p.register(); p.close()
    time.sleep(65) # neroshopd takes another port, and nobody reaches it, while the system still holds the old one
    option = {'multisig': 'Multisig', 'restart': 'Multisig', 'finalize': 'Finalize', 'escrow': 'Escrow'}[KIND]
    if arbiter: # all three enter the same one, before they log in
        a = address_of(arbiter)
        for p in both: (p.cfg / 'settings.json').write_text(json.dumps({**json.loads((p.cfg / 'settings.json').read_text()), 'experimental_escrow': True, 'escrow_arbiter': {'id': a, 'fee_address': a}}))
    # The seller lists first, the buyer comes online later
    seller.start_daemon(); seller.open(); seller.login(); sell(seller, option)
    buyer.start_daemon(); buyer.open(); buyer.login()
    if arbiter: arbiter.start_daemon(); arbiter.open(); arbiter.login()
    mine(20, buyer.address); mine(80); threading.Thread(target=keep_mining, daemon=True).start()
    before = until(lambda: (w := wallet(buyer))[0]['unlocked_balance'] and w, 60, 'no money for the buyer')[0]['balance']
    buyer.funds('Transactions')
    until(lambda: any_has(buyer.texts(), f'{before / UNIT:.12f}'), 60, 'the window does not show the money of the buyer'); buyer.shot('funds-before')
    buy(buyer, option); {'multisig': multisig, 'finalize': finalize, 'escrow': lambda b, s: multisig(b, s, arbiter), 'restart': lambda b, s: multisig(b, s, restart=True)}[KIND](buyer, seller)
    time.sleep(BLOCK * 12)
    (sb, st), (bb, bt) = until(lambda: (w := (wallet(seller), wallet(buyer)))[0][0]['unlocked_balance'] and w, 300, 'the seller has no money', 15)
    ins, outs = st.get('in', []), bt.get('out', []); need(len(ins) == 1 and len(outs) == 1, f'{len(ins)} payments in, {len(outs)} out')
    fee = json.loads(rpc('', path='get_transactions', txs_hashes=[ins[0]['txid']], decode_as_json=True)['txs'][0]['as_json'])['rct_signatures']['txnFee']
    R['chain'] = {'deposit_txid': outs[0]['txid'], 'payout_txid': ins[0]['txid'], 'seller_received': sb['balance'], 'payout_fee': fee,
        'buyer_paid': outs[0]['amount'], 'buyer_fee': outs[0]['fee'], 'buyer_before': before, 'buyer_after': bb['balance']}
    share = PRICE_XMR // 200 if arbiter else 0 # 0.5%
    expected = PRICE_XMR - share - (0 if KIND == 'finalize' else fee)
    need(sb['balance'] == expected, f"the seller has {sb['balance']}, expected {expected}")
    need(outs[0]['amount'] == PRICE_XMR and before - bb['balance'] == PRICE_XMR + outs[0]['fee'], 'the buyer paid another amount'); R['exact'] = True
    ends = [(seller, sb['balance']), (buyer, bb['balance'])]
    if arbiter:
        got = wallet(arbiter)[0]['balance']; R['chain']['arbiter_received'] = got; need(got == share, f'the arbiter has {got}, expected {share}'); ends.append((arbiter, got))
    time.sleep(10)
    for p in both: p.funds('Transactions'); time.sleep(1); p.shot('funds-after')
    for p, w in ends:
        want = f'{w / UNIT:.12f}'; until(lambda: any_has(p.texts(), want), 90, f'{p.name}: the window does not show {want}: {[x for x in p.texts() if "." in x][:12]}')
    R['windows_show_the_same'] = True

both = ()
try:
    pathlib.Path('/srv/check').mkdir(parents=True)
    start([APP / 'monero-wallet-rpc', '--rpc-bind-port', '18090', '--disable-rpc-login', '--wallet-dir', '/srv/check', '--daemon-address', '127.0.0.1:18081', '--trusted-daemon', '--allow-mismatched-daemon-version', '--log-level', '0'], 'wallet-rpc.log')
    main(); R['result'] = 'PASS'
except BaseException as e:
    R['result'] = 'FAIL'; R['error'] = str(e)[:1500]; traceback.print_exc()
    for p in both: # what the programs wait for
        if p.app and p.app.poll() is None:
            pid = sp.run(['pgrep', '-g', str(p.app.pid), '-x', 'neroshop'], capture_output=True, text=True).stdout.split()
            if pid: sp.run(['gdb', '-p', pid[-1], '-batch', '-ex', 'thread apply all bt 25'], stdout=open(OUT / f'{p.name}-threads.txt', 'wb'), stderr=sp.DEVNULL, timeout=120)
    for p in both:
        try:
            bad = p.find(id='backupText') or p.find(id='walletSeedRepeater') or p.find(id='seedInput')
            if not bad: p.shot('at-failure')
            say(p.name, 'screen:', [] if bad else [x[:160] for x in p.texts()][:70])
        except Exception as x: say(p.name, 'no picture:', x)
finally:
    for p in reversed(running):
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    # the logs of the programs must not hold the seeds of the test wallets either
    for p in both:
        for f in OUT.glob('*.log'):
            if getattr(p, 'words', None) and p.words in f.read_text(errors='replace'): R.setdefault('seed_in_log', []).append(f.name); f.unlink()
    (OUT / 'result.json').write_text(json.dumps(R, indent=1)); say('RESULT', KIND, R['result'], R.get('error', ''))
sys.exit(R['result'] != 'PASS')
