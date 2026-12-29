"""python3 flows.py {release|refund|arbiter|direct} APP_DIR OUT_DIR   (root, throw-away Linux machine).

Real windows for buyer, seller and (for arbiter) the arbiter, each in its own network namespace with its own neroshopd,
a stand-in for Tor, and two private regtest monerod. Only lines starting with STEP are meant for the public log."""
import pathlib, sys, urllib.request, statistics
HERE = pathlib.Path(__file__).resolve().parent
exec(compile((HERE / 'lablib.py').read_text(), 'lablib', 'exec'))
NAME = MODE.split('-')[0]; NOCUT = MODE.endswith('-nocut'); NODEIP = '10.199.0.1'; XMR = 10**12
def sh(c, check=True): return sp.run(c, shell=True, check=check, capture_output=True, text=True).stdout
def ms(): return int(time.time() * 1000)
exec(compile((HERE / 'nodes.py').read_text(), 'nodes', 'exec'))
R.update(flow=NAME, results={}, facts={})
ADDRESS = re.compile(r'^4[0-9A-Za-z]{94}$')
PRICE = XMR // 2
people = []; MINER = None

def fact(k, v): R['facts'][k] = v; say('FACT', k, json.dumps(v, default=str)[:900]); save()

def step(name, f):
    say('===', name)
    try:
        f(); R['results'][name] = 'ok'
    except BaseException as e:
        R['results'][name] = 'FAIL'; R.setdefault('errors', {})[name] = traceback.format_exc()[-3000:]
        for p in people:
            try:
                if p.app and p.app.poll() is None: p.shot(f'FAIL-{name}-{p.name}'); say(p.name, 'screen', [t[:200] for t in p.texts() if not re.match(r'\d+\.   ', t)][:60])
                else: say(p.name, 'window gone', p.app and p.app.poll())
            except BaseException as x: say('no screen', x)
        for p in people + ([seed] if 'seed' in globals() else []):
            try: fact(f'{p.name}.sockets', sp.run(p.ns('ss', '-tanp'), capture_output=True, text=True).stdout[-2500:])
            except BaseException as x: say('no sockets', x)
        if name == 'settled' and 'seed' in globals() and seed.daemon:
            # does the seed still read what joining nodes send, and what are its workers doing
            pid = sp.run(['pgrep', '-g', str(seed.daemon.pid), '-x', 'neroshopd'], capture_output=True, text=True).stdout.split()
            if pid:
                for cmd, out in ((['gdb', '-p', pid[0], '-batch', '-ex', 'thread apply all bt 25'], 'seed-stacks.txt'),
                                 (['timeout', '80', 'strace', '-f', '-tt', '-yy', '-s', '80', '-p', pid[0], '-e', 'trace=accept,accept4,recvfrom,sendto,close,shutdown'], 'seed-strace.txt')):
                    with open(OUT / out, 'wb') as f: sp.run(cmd, stdout=f, stderr=sp.STDOUT)
        save(); raise
    print('STEP', name, 'ok', file=sys.__stderr__, flush=True); save()

def person(name, screen, i, settings):
    p = (WinP if name == WIN else P)(name, screen, '1100x1000'); p.netup(i); people.append(p); p.variant = '.'
    (p.cfg / 'settings.json').write_text(json.dumps(settings))
    p.up(login=False); p.register(); p.ask('resize', w=1100, h=1000)
    return p

WIN = None
if pathlib.Path('/etc/xos.json').exists():
    exec(compile((HERE / 'xos/win_person.py').read_text(), 'win_person', 'exec'))
    WIN = XOS['who']; NOCUT = True; R['windows'] = WIN

def setup():
    global seed, seller, buyer, arbiter
    A.start(); B.start(); wallet_tool(); make_miner()
    seed = P('seed'); make_onion(seed); seed.variant = '.'; seed.start_daemon()
    base = {'experimental_escrow': True}
    arbiter = None
    if NAME == 'arbiter':
        arbiter = person('arbiter', ':13', 3, base)
        wallet('arbiter', arbiter.words, 1)
        address = jrpc(18090, 'get_address')['address']
        base = {**base, 'escrow_arbiter': {'id': address, 'fee_address': address}}
        (arbiter.cfg / 'settings.json').write_text(json.dumps(base))
    seller = person('seller', ':11', 1, base)
    buyer = person('buyer', ':12', 2, base)

def refreshing(p, cond, what, sec=400):
    def seen():
        if cond(): return True
        if p.find(text='Refresh'): p.click(text='Refresh')
        time.sleep(5); return False
    until(seen, sec, f'{p.name}: {what}: {p.lines()}', 3)

def accept(p):
    p.orders(); refreshing(p, lambda: p.find(text='Accept'), 'no Accept'); p.click(text='Accept'); p.click(text='Yes, do it')

def order():
    """listing, search, cart, checkout with the payment type of this flow"""
    option, choice = {'release': ('Multisig', 'Escrow without an arbiter'), 'refund': ('Multisig', 'Escrow without an arbiter'),
                      'arbiter': ('Escrow', 'Escrow with an arbiter'), 'direct': ('Finalize', 'Pay the seller directly')}[NAME]
    for p in (seller, buyer) + ((arbiter,) if arbiter else ()): p.reopen(A)
    seller.option = option; seller.sell('Twobox', [photo(0, (60, 120, 60), 'Twobox')])
    buyer.reopen(A)
    buyer.type('Twobox', id='searchField'); buyer.ask('click', id='searchButton')
    until(lambda: any('(Results: 1)' in t for t in buyer.texts()) and any('Twobox' in t for t in buyer.texts()), 180, 'no search result'); time.sleep(3)
    if not buyer.ask('click', id='productImage', nth=0).get('ok'): buyer.click(text='Twobox')
    buyer.wait(60, text='Add to cart'); time.sleep(1); buyer.click(text='Add to cart'); time.sleep(4)
    buyer.click(id='cartButton'); time.sleep(3); buyer.click(text='checkout') if buyer.find(text='checkout') else buyer.click(has='heckout', type='Button'); time.sleep(10)
    if buyer.find(text=choice): buyer.click(text=choice); time.sleep(2)
    for risk in ('I accept that the money can be locked forever', 'I trust this seller and accept the risk'):
        if buyer.find(text=risk): buyer.click(text=risk); time.sleep(1)
    buyer.shot('checkout')
    buyer.click(text='Place order'); time.sleep(20)

def open_escrow():
    buyer.orders(); buyer.click(sec=180, text='Open escrow (experimental)'); buyer.click(text='Yes, do it')
    accept(seller)
    if arbiter: accept(arbiter)
    def common():
        for p in (buyer, seller):
            if p.find(text='Refresh'): p.click(text='Refresh')
        time.sleep(6)
        return all(any(e.get('address') for e in p.escrows()) for p in (buyer, seller))
    until(common, 900, f'no escrow address: {buyer.lines()} {seller.lines()}', 3)
    addr = buyer.escrows()[0]['address']; need(addr == seller.escrows()[0]['address'], 'different addresses')
    for p in (buyer, seller) + ((arbiter,) if arbiter else ()):
        if p is arbiter: p.orders()
        def button(): return next((t for t in ('Back up to see the address', 'Back up') if p.find(text=t)), None)
        label = button() if p is arbiter else until(button, 180, f'{p.name}: no backup button', 2)
        if not label: continue
        p.click(text=label); p.wait(60, text='I saved it'); time.sleep(2)
        for attempt in range(6):
            if 'I saved it' not in p.texts(): break
            p.ask('click', text='I saved it'); time.sleep(2)
        need('I saved it' not in p.texts(), f'{p.name}: the backup dialog stays open')
    return addr

def fund_buyer():
    global buyer_address
    wallet('buyer', buyer.words, 1); buyer_address = jrpc(18090, 'get_address')['address']
    wallet('miner'); jrpc(18090, 'transfer', {'destinations': [{'address': buyer_address, 'amount': 3 * XMR}]}); mine(12); level()

def pay(address):
    """the buyer pays in the window; if that does not work, the same seed pays through wallet-rpc and this is recorded"""
    buyer.reopen(A)
    try:
        buyer.click(id='walletButton'); time.sleep(3); buyer.click(text='Send'); time.sleep(2)
        buyer.type(address, id='addressField'); buyer.type('0.5', id='amountField')
        def press():
            buyer.click(text='Transfer'); time.sleep(3)
            return not any('must be fully synced' in t for t in buyer.texts()) or buyer.click(text='OK')
        until(press, 240, 'wallet never synced', 10)
        if any('enter your wallet password' in t for t in buyer.texts()):
            # this session restored the wallet from its seed words: record which password the prompt accepts
            buyer.click(text='OK'); time.sleep(3); accepted = 'empty'
            if any('Password is incorrect' in t for t in buyer.texts()):
                fields = [f for f in buyer.find(type='TextField') if f['shown']]
                nth = next(i for i, f in enumerate(buyer.find(type='TextField')) if f == fields[-1])
                buyer.type(buyer.password, type='TextField', nth=nth); buyer.click(text='OK'); accepted = 'the one set at registration'
            fact('send_prompt_accepts', accepted)
        def sent():
            fact('send_page_after_ok', [t for t in buyer.texts() if re.search('(?i)sent|fail|error|password|sync', t)])
            return outgoing(buyer)
        until(sent, 180, f'nothing sent: {buyer.texts()[-15:]}', 5)
        buyer.shot('paid')
        fact('paid_in_window', True)
    except Exception:
        say(traceback.format_exc()); buyer.shot('FAIL-pay'); fact('paid_in_window', False)
        if not outgoing(buyer):
            until(lambda: (jrpc(18090, 'refresh'), jrpc(18090, 'get_balance'))[1]['unlocked_balance'] >= PRICE, 120, 'buyer has no money', 2)
            jrpc(18090, 'transfer', {'destinations': [{'address': address, 'amount': PRICE}]})

def outgoing(who):
    wallet(who.name, who.words, 1); jrpc(18090, 'refresh')
    t = jrpc(18090, 'get_transfers', {'out': True, 'pending': True, 'pool': True, 'account_index': 0})
    return [x for k in ('out', 'pending', 'pool') for x in t.get(k, [])]

def incoming(who):
    wallet(who.name, who.words, 1); jrpc(18090, 'refresh')
    return jrpc(18090, 'get_transfers', {'in': True, 'account_index': 0}).get('in', [])

def funded_for_seller():
    def ok():
        if shippable(): return True
        if seller.find(text='Refresh'): seller.click(text='Refresh')
        time.sleep(5); return False
    until(ok, 600, f'seller never sees the deposit: {seller.lines()}', 2)

def hard_kill(p):
    # only the program's own processes die, as in a crash or a forced close; the Tor it started is left to itself
    if p.name == WIN:
        p.kill(); began = time.time()
        try: p.start_daemon()
        except RuntimeError as e:
            r = agent('status'); fact(f'{p.name}.restart_at_once', {'ok': False, 'listens': r['listens'], 'tasks': r['tasks'], 'error': str(e)[-300:]})
            (OUT / f'{p.name}-failed-restart.log').write_text(p.text()); p.kill(); time.sleep(70); p.start_daemon()
        else: fact(f'{p.name}.restart_at_once', {'ok': True, 'seconds': round(time.time() - began), 'external_tor': 'External Tor detected' in p.text()})
        time.sleep(30); r = agent('status'); fact(f'{p.name}.after_restart', {'listens': r['listens'], 'tasks': r['tasks']})
        p.open(); p.login(); p.ask('resize', w=1100, h=1000); time.sleep(1); p.connect(A); time.sleep(2); p.orders(); return
    for pid in sp.run(['pgrep', '-g', str(p.daemon.pid), '-x', 'neroshopd'], capture_output=True, text=True).stdout.split():
        os.kill(int(pid), signal.SIGKILL)
    p.daemon.wait(30)
    if p.app and p.app.poll() is None: os.killpg(p.app.pid, signal.SIGKILL); p.app.wait(30)
    p.sock.close(); p.app = p.daemon = None
    if p.ipc: p.ipc.kill(); p.ipc.wait(30); p.ipc = None
    mark, began = p.log.stat().st_size, time.time()
    try: p.start_daemon()
    except RuntimeError as e:
        fact(f'{p.name}.restart_at_once', str(e)[-300:]); time.sleep(70); p.start_daemon()
    else: fact(f'{p.name}.restart_at_once', 'ok')
    time.sleep(30) # a Tor left behind has gone by now
    new = p.log.read_text(errors='replace')[mark:]
    fact(f'{p.name}.tor_after_30_s', sp.run(p.ns('ss', '-tlnp'), capture_output=True, text=True).stdout.count(':9052 '))
    fact(f'{p.name}.restart', {'seconds': round(time.time() - began), 'external_tor': 'External Tor detected' in new,
                               'addresses': re.findall(r'^.*?Address: *(\S{0,12})', new, re.M)})
    p.open(); p.login(); p.ask('resize', w=1100, h=1000); time.sleep(1); p.connect(A); time.sleep(2); p.orders()

def cut_network():
    (LOOP / 'cut').touch()
    for p in (seller, buyer): sh(f'iptables -I INPUT -i v-{p.name} -j DROP')
    for p in (seller, buyer):
        if p.find(text='Refresh'): p.click(text='Refresh')
    time.sleep(90)
    fact('cut.pages', {p.name: p.lines()[:8] for p in (seller, buyer)})
    need(seller.app.poll() is None and buyer.app.poll() is None, 'a window ended while the network was cut')
    (LOOP / 'cut').unlink()
    for p in (seller, buyer): sh(f'iptables -D INPUT -i v-{p.name} -j DROP')
    time.sleep(10)

def finished():
    def done():
        if all(x.get('finished') for p in (seller, buyer) for x in p.escrows()) and seller.escrows() and buyer.escrows(): return True
        mine(2); level()
        for p in (seller, buyer):
            if p.find(text='Refresh'): p.click(text='Refresh')
        return False
    until(done, 500, f'never settled: {buyer.lines()} {seller.lines()}', 8)
    mine(12); level(); seller.shot('settled'); buyer.shot('settled')

def one_deposit():
    out = outgoing(buyer)
    need(len(out) == 1, f'buyer has {len(out)} outgoing transfers')

def payout_to(winner):
    got = incoming(winner)
    mine_in = [x for x in got if x['amount'] < 3 * XMR and x['amount'] > PRICE // 2]
    fact(f'{winner.name}.received_xmr', [x['amount'] / XMR for x in got])
    need(len(mine_in) == 1, f'{winner.name} has {len(mine_in)} payouts')

def escrow_flow():
    state = {}
    step('order', order)
    step('escrow-open', lambda: state.update(addr=open_escrow()))
    step('deposit', lambda: (fund_buyer(), pay(state['addr'])))
    if NAME == 'release':
        def killed():
            for p in ((buyer if WIN == 'buyer' else seller,) if WIN else (buyer, seller)): hard_kill(p)
        if not WIN or XOS.get('kill'): step('kill-after-deposit', killed)
    step('funded', lambda: (mine(12), level(), seller.orders() if NAME != 'release' else None, funded_for_seller()))
    if NAME == 'release':
        if not NOCUT: step('network-cut', lambda: (cut_network(), funded_for_seller()))
        def restarted():
            for p in (seller, buyer): p.reopen(A)
            funded_for_seller()
        step('app-restart', restarted)
    def decide():
        buyer.reopen(A); seller.reopen(A)
        if NAME == 'release':
            refreshing(buyer, lambda: buyer.find(text='Approve release'), 'no Approve release'); buyer.click(text='Approve release'); buyer.click(text='Yes, do it')
        elif NAME == 'refund':
            refreshing(seller, lambda: seller.find(text='Refund buyer'), 'no Refund buyer'); seller.click(text='Refund buyer'); seller.click(text='Yes, do it')
        else:
            refreshing(buyer, lambda: buyer.find(text='Open dispute'), 'no Open dispute'); buyer.click(text='Open dispute'); buyer.click(text='Yes, do it')
            arbiter.reopen(A)
            refreshing(arbiter, lambda: any(f['enabled'] for f in arbiter.find(text='Rule for seller')), 'no Rule for seller', 600)
            arbiter.shot('dispute'); arbiter.click(text='Rule for seller'); arbiter.click(text='Yes, do it')
    step('decision', decide)
    step('settled', finished)
    step('payout', payout_to_buyer if NAME == 'refund' else lambda: payout_to(seller))
    step('one-deposit', one_deposit)

def payout_to_buyer():
    got = [x for x in incoming(buyer) if x['amount'] < PRICE + 1]
    fact('buyer.refund_xmr', [x['amount'] / XMR for x in got])
    need(len(got) == 1, f'buyer has {len(got)} refunds')

def direct_flow():
    state = {}
    step('order', order)
    def address():
        buyer.orders()
        def shown(): return next((t for t in buyer.texts() if ADDRESS.match(t)), None)
        refreshing(buyer, shown, 'no payment address'); state['addr'] = shown(); buyer.shot('direct-order')
    step('address', address)
    step('payment', lambda: (fund_buyer(), pay(state['addr']), mine(12), level()))
    def seen():
        got = incoming(seller); fact('seller.received_xmr', [x['amount'] / XMR for x in got])
        need([x['amount'] for x in got] == [PRICE], 'seller did not receive exactly the price')
    step('seller-received', seen)
    step('one-payment', one_deposit)
    def after():
        for p in (buyer, seller): p.reopen(A); time.sleep(10); p.shot('direct-after-restart')
    step('after-restart', after)

failed = False
try:
    step('setup', setup)
    direct_flow() if NAME == 'direct' else escrow_flow()
except BaseException:
    failed = True
    done = list(R['results'])
    print('STEP', done[-1] if done else 'setup', 'FAIL', file=sys.__stderr__, flush=True)
finally:
    (LOOP / 'cut').unlink(missing_ok=True)
    if WIN:
        try: collect_windows()
        except Exception: say(traceback.format_exc())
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
    sys.exit(1 if failed else 0)
