"""python3 putreply.py {before|after} APP_DIR OUT_DIR   (root, throw-away Linux machine).

Peers that receive but never answer (SIGSTOP): register an account, change stock, place an order, and place an order and
close the program at once. Measures the wait in the window, any error shown, what the own daemon stored, and whether the
records reach the peer after it runs again. Only lines starting with STEP are meant for the public log."""
import pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
exec(compile((HERE / 'lablib.py').read_text(), 'lablib', 'exec'))
BUILD = MODE
R.update(variant=BUILD, results={})


def public(*words): print('STEP', *words, file=sys.__stderr__, flush=True)


class P(Person):
    def reveal(s, **q):
        nth = q.get('nth', 0)
        for _ in range(8):
            f = s.wait(**q)[nth]
            if f['whole'] and f['shown']: return f
            s.ask('eval', expr='(function(){var a=[],p=parent; while(p){ if(p.contentY!==undefined && p.contentHeight>p.height) a.unshift(p); p=p.parent} for(var i=0;i<a.length;i++){var q=a[i]; var d=mapToItem(q,0,0).y-q.height/2; q.contentY=Math.max(q.originY||0,Math.min(q.contentY+d,(q.originY||0)+q.contentHeight-q.height))} return a.length})()', **{**q, 'nth': nth}); time.sleep(0.6)
        raise RuntimeError(f'cannot scroll to {q}')

    def records(s):
        """every record our own neroshopd has saved: key -> kind"""
        out = {}
        for path in s.home.glob('**/data.sqlite3'):
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
            try:
                for key, value in db.execute('SELECT key, value FROM hash_table'):
                    try: v = json.loads(value)
                    except (ValueError, TypeError): v = None
                    out[key] = (v.get('metadata') if isinstance(v, dict) else None) or 'other'
            except sqlite3.OperationalError: pass
            db.close()
        return out

    def sell(s, name, picture):
        (s.home / 'root/pics/p0.png').write_bytes(picture)
        s.click(id='shopButton'); s.click(text='Inventory', type='Button'); s.click(id='addProductButton'); s.wait(id='productNameField')
        s.type(name, id='productNameField'); s.click(id='currencyBox'); time.sleep(0.6); s.click(text='XMR')
        s.type('0.5', id='productPriceField'); s.type('10', id='productQuantityField'); s.type('For testing: ' + name, id='productDescriptionEdit')
        s.reveal(id='chooseFileButton')
        need(s.ask('click', id='chooseFileButton', nth=0).get('ok'), 'choose file'); time.sleep(1)
        r = s.ask('file', value='/home/root/pics/p0.png'); need(r.get('ok'), f'file dialog: {r}'); time.sleep(2)
        for t in ('Finalize', 'Monero', 'Shipping', 'Standard'):
            if s.find(text=t, type='CheckBox') and not s.reveal(text=t, type='CheckBox').get('checked'): s.click(text=t, type='CheckBox')
        s.reveal(id='listProductButton'); s.click(id='listProductButton')
        until(lambda: not s.find(id='productNameField'), 90, 'the item window did not close: ' + str(s.texts())[:600]); time.sleep(2)

    def to_checkout(s):
        s.type('Twobox', id='searchField'); s.ask('click', id='searchButton')
        until(lambda: any('Twobox' in t for t in s.texts()) and s.find(id='productImage'), 180, f'no search result: {s.texts()[:12]}'); time.sleep(3)
        if not s.ask('click', id='productImage', nth=0).get('ok'): s.click(text='Twobox')
        s.wait(60, text='Add to cart'); time.sleep(1); s.click(text='Add to cart'); time.sleep(4)
        s.click(id='cartButton'); time.sleep(3); s.click(text='checkout'); time.sleep(3); s.wait(text='Place order')


def quantities(p):
    out = []
    for path in p.home.glob('**/data.sqlite3'):
        db = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
        for key, value in db.execute('SELECT key, value FROM hash_table'):
            try: v = json.loads(value)
            except (ValueError, TypeError): continue
            if isinstance(v, dict) and v.get('metadata') == 'listing': out.append((key, v.get('quantity')))
        db.close()
    return out


def messages(p):
    return [t for t in p.texts() if re.search(r'confirm|Could not|Failed|failed|not connected|daemon|disk', t)]


def timed(p, row, done, **button):
    """click once; how long the window does not answer, and how long until the page shows the result"""
    p.wait(**button); p.reveal(**button)
    later = threading.Timer(3, lambda: p.grab(OUT / 'shots' / f'{BUILD}-{p.name}-3s-after-click-{len(R["results"])}.png'))
    later.start()
    began = time.time()
    r = p.ask('click', **button)
    row['window_blocked_s'] = round(time.time() - began, 2)
    need(r.get('ok'), f'click {button}: {r}')
    got = None
    while time.time() - began < 90:
        if done(): got = 'done'; break
        if messages(p): got = 'error'; break
        time.sleep(0.2)
    row['result_s'] = round(time.time() - began, 2); row['result'] = got or 'nothing within 90 s'; row['messages'] = messages(p)
    later.join()


def freeze(*people_):
    for p in people_: os.killpg(p.daemon.pid, signal.SIGSTOP)


def thaw(*people_):
    for p in people_: os.killpg(p.daemon.pid, signal.SIGCONT)


def delivered(peer, keys, sec):
    """seconds until the peer's own daemon has every key; None if that does not happen"""
    began = time.time(); left = set(keys)
    while True:
        for key in list(left):
            r = peer.call('record', key=key)
            if r.get('found'): left.discard(key)
        if not left: return round(time.time() - began, 1)
        if time.time() - began > sec: return None
        time.sleep(3)


def case(name, actor, others, action, close=False):
    row = R['results'][name] = {}
    say('===', name)
    frozen = []
    try:
        time.sleep(20)
        before = actor.records()
        freeze(*others); frozen = others; time.sleep(3)
        action(row)
        actor.shot(name)
        if close:
            began = time.time(); actor.close_window(); row['window_close_s'] = round(time.time() - began, 2)
        time.sleep(3)
        new = {k: v for k, v in actor.records().items() if k not in before}
        row['stored_by_own_daemon'] = new and sorted(new.values()) or []
        if close:
            try: actor.daemon.wait(120); row['daemon_ended_s'] = round(time.time() - began, 1)
            except sp.TimeoutExpired: row['daemon_ended_s'] = None
        thaw(*others); frozen = []
        peer = others[0] if others else seller
        (LOOP / 'hole').unlink(missing_ok=True)
        if close:
            row['on_peer_before_reopen_s'] = delivered(peer, new, 30) if new else None
            if actor.daemon.poll() is not None: actor.start_daemon()
            actor.open(); actor.login()
            row['still_stored_after_reopen'] = all(k in actor.records() for k in new)
            actor.shot(name + '-reopened')
        row['on_peer_after_s'] = delivered(peer, new, 150 if close else 420) if new else None
        if close and new and row['on_peer_after_s'] is None:
            row['peer_can_fetch_while_buyer_runs'] = all(peer.call('fetch', key=k).get('found') for k in new)
            public(name, f"peer-can-fetch={row['peer_can_fetch_while_buyer_runs']}")
            # the daemon publishes what it holds once more when the program is closed
            actor.close_window(); actor.daemon.wait(150)
            row['on_peer_after_second_close_s'] = delivered(peer, new, 60)
            public(name, f"after-second-close={row['on_peer_after_second_close_s']}")
            actor.start_daemon(); actor.open(); actor.login()
        public(name, 'result=' + str(row.get('result')), f"blocked={row.get('window_blocked_s')}s", f"shown={row.get('result_s')}s",
               f"stored={len(new)}", f"on_peer={row.get('on_peer_after_s')}")
    except BaseException as e:
        row['failed'] = traceback.format_exc()[-2000:]
        try: actor.shot('FAIL-' + name); row['screen'] = actor.texts()[:40]
        except BaseException: pass
        public(name, 'FAIL')
    finally:
        if frozen: thaw(*frozen)
        say(name, json.dumps(row)[:1500]); save()


failed = False
try:
    seed = P('seed'); make_onion(seed); seed.variant = BUILD; seed.start_daemon()
    seller, buyer = P('seller', ':11', '1100x1000'), P('buyer', ':12', '1100x1000')
    newbie = P('newbie', ':13', '1100x1000')
    for p in (seller, buyer):
        p.variant = BUILD; p.up(login=False); p.register(); p.ask('resize', w=1100, h=1000)
    seller.holder()
    public('setup', 'two accounts')
    seller.sell('Twobox', photo(0, (60, 120, 60), 'Twobox'))
    public('setup', 'listed')

    newbie.variant = BUILD; newbie.up(login=False); newbie.ask('resize', w=1100, h=1000)
    password = secrets.token_hex(12)
    newbie.click(id='newUserButton'); time.sleep(3)
    if not newbie.find(id='walletNameField'): newbie.click(id='newUserButton')
    newbie.type(newbie.name, id='walletNameField')
    newbie.type(password, id='walletPasswordField'); newbie.type(password, id='walletPasswordConfirmField'); newbie.click(id='generateKeysButton')
    words = until(lambda: [m[2] for f in newbie.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
    newbie.words = ' '.join(words)
    newbie.click(id='walletPageNextButton'); newbie.type(newbie.name, id='optNameField')
    time.sleep(15)
    case('register', newbie, [seller, buyer, seed],
         lambda row: timed(newbie, row, lambda: newbie.find(id='walletButton'), id='registerButton'))

    def stock(row):
        seller.click(id='editIcon'); time.sleep(1)
        seller.type('7', id='quantityField')
        timed(seller, row, lambda: not seller.find(id='saveQuantityButton'), id='saveQuantityButton')
        time.sleep(2); row['quantity_in_own_daemon'] = [v[1] for v in quantities(seller)]
    seller.click(id='shopButton'); seller.click(text='Inventory', type='Button'); time.sleep(5)
    case('stock', seller, [buyer, seed], stock)

    def order(row):
        timed(buyer, row, lambda: 'order' in buyer.records().values(), text='Place order')
    buyer.to_checkout()
    case('order', buyer, [seller, seed], order)

    def quick(row):
        buyer.wait(text='Place order'); buyer.reveal(text='Place order')
        began = time.time(); r = buyer.ask('click', text='Place order'); row['window_blocked_s'] = round(time.time() - began, 2)
        need(r.get('ok'), str(r)); row['messages'] = messages(buyer)
    buyer.close_window(); buyer.open(); buyer.login(); buyer.ask('resize', w=1100, h=1000); buyer.to_checkout()
    case('order-then-close', buyer, [seller, seed], quick, close=True)

    def lost(row):
        (LOOP / 'hole').touch(); quick(row)
    # the restarted daemon holds no listings yet: a new one reaches it
    seller.sell('Twobox two', photo(0, (120, 60, 60), 'two')); time.sleep(15)
    buyer.ask('resize', w=1100, h=1000); buyer.to_checkout()
    case('order-lost-then-close', buyer, [], lost, close=True)
except BaseException:
    failed = True
    R['setup_error'] = traceback.format_exc()[-3000:]
    say(R['setup_error'])
    for p in [x for x in (globals().get('seller'), globals().get('buyer'), globals().get('newbie')) if x]:
        try: p.shot('FAIL-setup'); say(p.name, p.texts()[:40])
        except BaseException: pass
    public('setup', 'FAIL')
finally:
    for p in reversed(running):
        try:
            os.killpg(p.pid, signal.SIGCONT); stop(p, 5)
        except Exception: pass
    for p in ROOT.glob('**/keys/*.key'): p.unlink()
    for f in OUT.glob('*.log'):
        data = f.read_text(errors='replace')
        for name in ('seller', 'buyer', 'newbie'):
            p = globals().get(name)
            if p and p.words: data = data.replace(p.words, '[seed]')
        f.write_text(data)
    save()
    sys.exit(1 if failed else 0)
