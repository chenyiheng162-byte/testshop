#!/usr/bin/env python3
"""Drives one build of neroshop inside Xvfb + a session bus: AT-SPI trees, Tab order, Orca speech, activation.
usage: a11y.py <bin dir> <harness dir> <out dir> <kind>"""
import json, os, re, subprocess, sys, time

BIN, T, OUT, KIND = sys.argv[1:5]
WORK = os.environ['NS_WORK']
ORCA_LOG = OUT + '/orca-debug.log'
seq = 0

def sh(*a):
    return subprocess.run(a, capture_output=True, text=True, timeout=60)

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
    time.sleep(1.2)

def walk_tab(back=False):
    stops, seen = [], []
    for _ in range(90):
        mark = size()
        key('shift+Tab' if back else 'Tab', 0.7)
        _, n = focused(tree())
        i = ident(n)
        if i in seen and i is not None:
            stops.append(dict(cycle_to=seen.index(i)))
            break
        seen.append(i)
        stops.append(dict(node=n, speech=speech(mark)))
        if len(seen) > 6 and all(x is None for x in seen[-6:]):
            break
    return stops

def activate(code, stops):
    """For every distinct kind of Tab stop: reopen, Tab to it, press the key, see what changed."""
    results, done = [], {}
    for index, stop in enumerate(stops):
        n = stop.get('node')
        if not n or n['role'] in ('text', 'entry', 'password text', 'spin button'):
            continue
        family = (n['role'], re.sub(r'\d+', '#', n['name']))
        done[family] = done.get(family, 0) + 1
        if done[family] > 1 or len(done) > 28:
            continue
        for k in ('space', 'Return', 'KP_Enter', 'action'):
            if k == 'KP_Enter' and n['role'] not in ('push button', 'list item'):
                continue
            open_page(code)
            for _ in range(index + 1):
                key('Tab', 0.06)
            time.sleep(0.4)
            before_nodes = tree()
            at, now = focused(before_nodes)
            if not now or (now['role'], now['name']) != (n['role'], n['name']):
                results.append(dict(role=n['role'], name=n['name'], key=k, result='could not return to it, got %r' % (ident(now),)))
                continue
            before = cmd('state()')
            if k == 'action':
                if not now['actions']:
                    results.append(dict(role=n['role'], name=n['name'], key=k, result='no action'))
                    continue
                sh('python3', T + '/dump.py', 'press', str(at))
            else:
                key(k, 0.1)
            time.sleep(1.2)
            after = cmd('state()')
            changed = {x: [before[x], after[x]] for x in after if before.get(x) != after[x]}
            tree_changed = shown(before_nodes) != shown(tree())
            results.append(dict(role=n['role'], name=n['name'], key=k, actions=now['actions'], changed=changed, tree_changed=tree_changed))
            sh('xdotool', 'key', 'Escape') if changed.get('dialogs') else None
    return results

def page(name, code, activation=True, tabs=True):
    print('== page', name, flush=True)
    try:
        open_page(code)
        r = dict(state=cmd('state()'), tree=tree())
        sh('import', '-window', 'root', '%s/%s.png' % (OUT, name))
        if tabs:
            r['tab'] = walk_tab()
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
# our own registry under gdb, so that a crash of it leaves a backtrace
addr = sh('dbus-send', '--session', '--print-reply=literal', '--dest=org.a11y.Bus', '/org/a11y/bus', 'org.a11y.Bus.GetAddress').stdout.strip()
registry = subprocess.Popen(['gdb', '-batch', '-ex', 'run', '-ex', 'bt', '--args', '/usr/libexec/at-spi2-registryd'],
                            env=dict(os.environ, DBUS_SESSION_BUS_ADDRESS=addr, AT_SPI_BUS_ADDRESS=addr), stdout=open(OUT + '/registry.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(4)
orca = subprocess.Popen(['orca', '--replace', '--debug', '--debug-file=' + ORCA_LOG],
                        stdout=open(OUT + '/orca.out', 'w'), stderr=subprocess.STDOUT)
time.sleep(8)
env = dict(os.environ, NS_BENCH=T + '/a11y.qml', QT_LINUX_ACCESSIBILITY_ALWAYS_ON='1', QT_ACCESSIBILITY='1')
app = subprocess.Popen(['stdbuf', '-oL', './neroshop'], cwd=BIN, env=env, stdout=open(OUT + '/app.log', 'w'), stderr=subprocess.STDOUT)
time.sleep(8)
try:
    sh('xdotool', 'search', '--sync', '--name', '^neroshop', 'windowactivate', '--sync')
    cmd('made = JSON.parse(Bench.read(work + "/data.json")); 1')

    # before login
    page('01-login', 'mainStack().currentIndex = 0; pageStack.currentItem.forceActiveFocus()')
    if os.environ.get('ONLY_FIRST'):
        sys.exit(0)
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
    listing = 'Backend.getListings(false, false)'
    item = '%s.filter(function(x) { return x.seller_id === made.seller.id })[0]' % listing
    page('04-home', url('HomePage'))
    page('05-catalog-grid', url('CatalogPage', '{model: %s}' % listing))
    page('06-catalog-list', url('CatalogPage', '{model: %s}' % listing) + '; find(pageStack.currentItem, /StackLayout/); settingsDialog.catalogViewBox.currentIndex = 1', activation=False)
    cmd('settingsDialog.catalogViewBox.currentIndex = 0')
    page('07-product', url('ProductPage', '{model: %s}' % item))
    page('08-seller', url('ProfilePage', '{productModel: %s}' % item))
    page('09-cart', url('CartPage'))
    page('10-checkout', url('OrderCheckoutPage'), activation=False)
    page('11-messages', url('subpages/MessagesPage'))
    page('12-inventory', url('subpages/StorePage'), activation=False)
    page('13-orders', url('subpages/OrdersPage'), activation=False)
    page('14-account', url('subpages/AccountPage'), activation=False)
    for i in range(4):
        page('15-wallet-%d' % i, url('subpages/WalletPage') + '; var t = find(pageStack.currentItem, /TabBar/)[0]; if (t) t.currentIndex = %d' % i, activation=i == 0)
    n = cmd('var s = find(settingsDialog.contentItem, /StackLayout/); s.length ? s[0].count : 1') or 1
    for i in range(n):
        page('16-settings-%d' % i, url('HomePage') + '; settingsDialog.open(); settingsDialog.currentIndex = %d' % i, activation=i == 0)
    page('17-add-product', url('subpages/StorePage') + '; var d = find(pageStack.currentItem, /ProductDialog/)[0]; d.open(); 1', activation=False)
finally:
    for p in (app, orca, wm):
        p.kill()
