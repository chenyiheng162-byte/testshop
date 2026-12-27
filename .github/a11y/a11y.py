#!/usr/bin/env python3
"""Drives one build of neroshop inside Xvfb + a session bus: AT-SPI trees, Tab order, Orca speech, activation.
usage: a11y.py <bin dir> <harness dir> <out dir> <kind>"""
import json, os, re, subprocess, sys, time

BIN, T, OUT, KIND = sys.argv[1:5]
WORK = os.environ['NS_WORK']
ORCA_LOG = OUT + '/orca-debug.log'
seq = 0

def sh(*a):
    t = time.time()
    r = subprocess.run(a, capture_output=True, text=True, timeout=120)
    if time.time() - t > 2:
        print('slow %.1f s: %s' % (time.time() - t, ' '.join(a)[:120]), flush=True)
    return r

def cmd(code, limit=60):
    global seq
    seq += 1
    with open(WORK + '/cmd.tmp', 'w') as f:
        json.dump(dict(id=seq, code=code), f)
    os.replace(WORK + '/cmd.tmp', WORK + '/cmd.json')
    end = time.time() + limit
    while time.time() < end:
        try:
            a = json.load(open(WORK + '/ack.json'))
            if a['id'] == seq:
                if not a['ok']:
                    print('driver error', code, a['value'], flush=True)
                return a.get('value')
        except (OSError, ValueError):
            pass
        if app.poll() is not None:
            sys.exit('application exited %s' % app.returncode)
        time.sleep(0.05)
    sys.exit('driver did not answer: ' + code)

def tree():
    r = sh('python3', T + '/dump.py', 'tree', WORK + '/tree.json')
    if r.returncode:
        print('dump failed', r.stderr[-600:], flush=True)
        return []
    return json.load(open(WORK + '/tree.json'))

def focused(nodes):
    hits = [(i, n) for i, n in enumerate(nodes) if 'focused' in n['states'] and n['role'] not in ('application', 'frame', 'window')]
    return hits[-1] if hits else (None, None)

def ident(n):
    return None if n is None else (n['role'], n['name'], tuple(n['box'] or ()))

def key(k, wait=0.2):
    sh('xdotool', 'key', '--clearmodifiers', k)
    time.sleep(wait)

def speech(since):
    try:
        with open(ORCA_LOG, errors='replace') as f:
            f.seek(since)
            return [m.group(1) for m in re.finditer(r"SPEECH OUTPUT: '(.*?)'", f.read())]
    except OSError:
        return []

def size():
    return os.path.getsize(ORCA_LOG) if os.path.exists(ORCA_LOG) else 0

def shown(nodes):
    return [(n['role'], n['name'], 'checked' in n['states']) for n in nodes]

def open_page(code):
    cmd('reset()')
    time.sleep(0.3)
    cmd(code)
    time.sleep(2.5)

def walk_tab(back=False):
    """Press Tab until the first stop comes round again (or nothing moves any more)."""
    stops, seen = [], []
    for _ in range(100):
        mark = size()
        key('shift+Tab' if back else 'Tab', 0.7)
        _, n = focused(tree())
        i = (ident(n), str(cmd('focusInfo()')))
        if seen and i == seen[0]:
            stops.append(dict(cycle_to=0))
            break
        seen.append(i)
        stops.append(dict(node=n, item=cmd('focusInfo()'), speech=speech(mark)))
        if len(seen) > 4 and len(set(seen[-4:])) == 1 and not stops[-1]['speech']:
            stops.append(dict(stuck=True))
            break
    return stops

def activate(code, stops):
    """For every distinct kind of Tab stop: reopen, focus it, press the key, see what changed."""
    results, done = [], {}
    for stop in stops:
        n = stop.get('node')
        if not n or n['role'] in ('text', 'password text'):
            continue
        family = (n['role'], re.sub(r'\d+', '#', n['name']))
        if family in done or len(done) >= 14:
            continue
        done[family] = True
        for k in (('Up',) if n['role'] == 'spin button' else ('space', 'Return', 'action')):
            if n['name'] == 'Connect' or n['name'].startswith('http://'):
                continue  # connecting blocks the GUI with no network
            print('     activate %s %r %s' % (n['role'], n['name'], k), time.strftime('%T'), flush=True)
            open_page(code)
            nodes = tree()
            at = next((i for i, m in enumerate(nodes) if ident(m) == ident(n)),
                      next((i for i, m in enumerate(nodes) if m['name'] == n['name'] and m['role'] == n['role']), None))
            if at is None:
                results.append(dict(role=n['role'], name=n['name'], key=k, result='not found again'))
                continue
            if 'SetFocus' in nodes[at]['actions']:
                sh('python3', T + '/dump.py', 'press', str(at), 'SetFocus')
                time.sleep(0.3)
            before_nodes = tree()
            at, now = focused(before_nodes)
            if not now or (now['role'], now['name']) != (n['role'], n['name']):
                results.append(dict(role=n['role'], name=n['name'], key=k, result='could not focus it, got %r' % (ident(now),)))
                continue
            before = cmd('state()')
            mark = size()
            if k == 'action':
                first = next((a for a in now['actions'] if a != 'SetFocus'), None)
                if not first:
                    results.append(dict(role=n['role'], name=n['name'], key=k, result='no action'))
                    continue
                sh('python3', T + '/dump.py', 'press', str(at), first)
            else:
                key(k, 0.1)
            time.sleep(1.0)
            after = cmd('state()')
            changed = {x: [before[x], after[x]] for x in after if before.get(x) != after[x]}
            print('       ->', changed, flush=True)
            results.append(dict(role=n['role'], name=n['name'], key=k, actions=now['actions'], changed=changed,
                                tree_changed=shown(before_nodes) != shown(tree()), speech=speech(mark),
                                focus_after=ident(focused(tree())[1])))
            if changed.get('dialogs'):
                sh('xdotool', 'key', 'Escape')
    return results

def page(name, code, activation=True, tabs=True):
    only = os.environ.get('PAGES', '').split()
    if only and not name.startswith(tuple(only)):
        return
    print('== page', name, time.strftime('%T'), flush=True)
    try:
        open_page(code)
        r = dict(state=cmd('state()'), tree=tree())
        sh('import', '-window', 'root', '-resize', '50%%', '%s/%s.png' % (OUT, name))
        if tabs:
            r['tab'] = walk_tab()
            print('   tab walk done', time.strftime('%T'), len(r['tab']), flush=True)
            open_page(code)
            r['backtab'] = walk_tab(back=True)
        if activation:
            r['activate'] = activate(code, r['tab'])
        r['state_end'] = cmd('state()')
        print('   nodes %d, tab stops %d, activations %d' % (len(r['tree']), len(r.get('tab', [])), len(r.get('activate', []))), flush=True)
    except Exception as e:  # one page failing must not lose the others
        r = dict(error=repr(e))
        print('   ERROR', e, flush=True)
    json.dump(r, open('%s/%s.json' % (OUT, name), 'w'), indent=1)

wm = subprocess.Popen(['openbox'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
sh('dbus-send', '--session', '--print-reply', '--dest=org.a11y.Bus', '/org/a11y/bus',
   'org.freedesktop.DBus.Properties.Set', 'string:org.a11y.Status', 'string:IsEnabled', 'variant:boolean:true')
# Orca leaves its debug file block-buffered; open it line-buffered so speech can be read as it happens
# No sound card here and speech-dispatcher never answers the first sentence, which would freeze Orca: the text is
# still written to the debug log ("SPEECH OUTPUT"), it is just not handed to a synthesiser.
unbuffered = ('import builtins, runpy, sys, speechd; o = builtins.open; log = sys.argv[1]; '
              '[setattr(speechd.SSIPClient, n, lambda *a, **k: None) for n in ("speak", "char", "key", "sound_icon")]; '
              'builtins.open = lambda f, *a, **k: o(f, "w", 1) if f == log else o(f, *a, **k); '
              'sys.argv = ["/usr/bin/orca", "--replace", "--debug", "--debug-file=" + log]; runpy.run_path("/usr/bin/orca", run_name="__main__")')
orca = subprocess.Popen(['python3', '-c', unbuffered, ORCA_LOG],
                        stdout=open(OUT + '/orca.out', 'w'), stderr=subprocess.STDOUT)
time.sleep(8)
env = dict(os.environ, NS_BENCH=T + '/a11y.qml', QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1', QT_ACCESSIBILITY='1')
app = subprocess.Popen(['stdbuf', '-oL', './neroshop'], cwd=BIN, env=env, stdout=open(OUT + '/app.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(8)
try:
    sh('xdotool', 'search', '--sync', '--name', '^neroshop', 'windowactivate', '--sync')
    def probe(label):
        cmd('Bench.begin(); 1')
        time.sleep(5)
        stall = cmd('Bench.stall()')
        t = time.time(); n = len(tree()); print('probe', label, 'longest GUI stall ms', stall, 'dump nodes', n, 'seconds %.1f' % (time.time() - t), flush=True)
    probe('before')
    print('timers slowed', cmd('calm()'), flush=True)
    probe('after')
    print('window height', cmd('tall()'), flush=True)
    cmd('made = JSON.parse(Bench.read(work + "/data.json")); 1')

    # before login
    page('01-login', 'mainStack().currentIndex = 0; pageStack.currentItem.forceActiveFocus()')
    page('02-register-wallet', 'mainStack().currentIndex = 1; pageStack.currentItem.forceActiveFocus()', activation=False)
    page('03-register-user', 'mainStack().currentIndex = 2; pageStack.currentItem.forceActiveFocus()', activation=False)
    cmd('mainStack().currentIndex = 0')
    print('login', cmd('Backend.loginWithWalletFile(Wallet, made.buyer.file, "benchpassword1", User)', 120), 'cart', cmd('User.cartQuantity'), flush=True)
    time.sleep(2)
    for i in (1, 2):
        cmd('User.listProduct("Own item %d", "My own listing", 1.0, [], "", 0, [], [], [], 5, 0.5, "XMR", "New", "Worldwide", 5, [0], [0], [0], [], [], [])' % i, 120)
    cmd('Wallet.nodeConnect("127.0.0.1", "18081"); 1', 60)
    time.sleep(10)
    print('node connected', cmd('Wallet.isConnectedToDaemon()'), flush=True)
    cmd('User.addToCart(made.sold[0], 1)', 120)
    cmd('User.rateSeller(made.seller.id, 1, "quick to ship"); User.rateItem(made.sold[0], 4, "as described"); 1', 120)
    time.sleep(3)

    def url(p, props=None):
        return 'open("qrc:/qml/pages/%s.qml"%s)' % (p, ', ' + props if props else '')
    cmd('listings().length')
    time.sleep(8)
    print('listings', cmd('listings().length'), flush=True)
    listing = 'listings()'
    item = '%s.filter(function(x) { return x.seller_id === made.seller.id })[0]' % listing
    page('04-home', url('HomePage'))
    page('05-catalog-grid', url('CatalogPage', '{searchTerm: ""}'))
    page('06-catalog-list', url('CatalogPage', '{searchTerm: ""}') + '; find(pageStack.currentItem, /StackLayout/); settingsDialog.catalogViewBox.currentIndex = 1', activation=False)
    cmd('settingsDialog.catalogViewBox.currentIndex = 0')
    page('07-product', url('ProductPage', '{model: %s}' % item))
    page('08-seller', url('ProfilePage', '{productModel: %s}' % item))
    page('09-cart', url('CartPage'))
    page('10-checkout', url('OrderCheckoutPage'), activation=False)
    page('11-messages', url('subpages/MessagesPage'))
    page('12-inventory', url('subpages/StorePage'), activation=False)
    page('12-inventory-list', url('subpages/StorePage') + '; var t = find(pageStack.currentItem, /TabBar/)[0]; if (t) t.currentIndex = 1')
    page('13-orders', url('subpages/OrdersPage'), activation=False)
    page('14-account', url('subpages/AccountPage'), activation=False)
    for i in range(4):
        page('15-wallet-%d' % i, url('subpages/WalletPage') + '; var t = find(pageStack.currentItem, /TabBar/)[0]; if (t) t.currentIndex = %d' % i, activation=i == 0)
    n = cmd('var s = find(settingsDialog.contentItem, /StackLayout/); s.length ? s[0].count : 1') or 1
    for i in range(n):
        page('16-settings-%d' % i, url('HomePage') + '; settingsDialog.open(); settingsDialog.currentIndex = %d' % i, activation=i < 2)
    page('17-add-product', url('subpages/StorePage') + '; var t = find(pageStack.currentItem, /TabBar/)[0]; if (t) t.currentIndex = 1; var d = find(pageStack.currentItem, /ProductDialog/)[0]; d.open(); 1', activation=False)
finally:
    for p in (app, orca, wm):
        p.kill()
