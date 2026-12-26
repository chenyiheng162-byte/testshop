"""Real neroshopd and real neroshop GUI under Xvfb. 30 listings are put into the daemon over IPC, then the catalog
page is paged through with real mouse clicks and key presses (xdotool). usage: drive.py <dir of the binaries> <out dir>"""
import datetime, hashlib, json, os, pathlib, re, subprocess as sp, sys, threading, time, uuid
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); import moneysig
BIN = pathlib.Path(sys.argv[1]).resolve(); OUT = pathlib.Path(sys.argv[2]).resolve(); OUT.mkdir(parents=True, exist_ok=True)
os.environ['DISPLAY'] = ':99'
procs = []; state = {}; fails = 0

def start(*cmd, **kw):
    p = sp.Popen([str(c) for c in cmd], **kw); procs.append(p); return p

def check(name, ok):
    global fails; fails += not ok; print('PASS' if ok else 'FAIL', name, '' if ok else {k: v for k, v in state.items()}, flush=True)

def wait(f, sec=30):
    end = time.time() + sec
    while time.time() < end:
        if state and f(state): time.sleep(1.2); return True
        time.sleep(.2)
    return False

def x(*a): sp.run(['xdotool', *map(str, a)], check=True)
def click(name): x('mousemove', '--sync', *state[name]); time.sleep(.3); x('click', 1)
def shot(name): sp.run(['import', '-window', 'root', str(OUT / name)], check=True)

def main():
    start('Xvfb', ':99', '-screen', '0', '1280x900x24', stdout=sp.DEVNULL, stderr=sp.DEVNULL); time.sleep(2)
    start(BIN / 'neroshopd', cwd=BIN, stdout=open(OUT / 'daemon.log', 'w'), stderr=sp.STDOUT)
    ipc = start('python3', HERE / 'ipc.py', stdin=sp.PIPE, stdout=sp.PIPE, text=True)
    assert 'ready' in ipc.stdout.readline(), 'no IPC'
    key = moneysig.Key(); names = []
    for n in range(1, 31):
        i = str(uuid.uuid4())
        v = {'id': i, 'seller_id': key.address, 'quantity': 3, 'price': float(n), 'currency': 'USD', 'condition': 'New', 'location': 'Worldwide',
             'date': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'signature': key.sign(i),
             'payment_coins': ['Monero'], 'payment_options': ['Escrow'], 'delivery_options': ['Shipping'],
             'product': {'name': f'Test listing {n:02}', 'description': 'Only in a private test', 'category': 'Miscellaneous',
                         'images': [{'name': 'a.jpg', 'id': 0}]}, 'metadata': 'listing'}
        v = json.dumps(v, sort_keys=True, separators=(',', ':'))
        ipc.stdin.write(json.dumps({'q': 'put', 'key': hashlib.sha3_256(v.encode()).hexdigest(), 'value': v}) + '\n'); ipc.stdin.flush()
        r = json.loads(ipc.stdout.readline()); assert 'error' not in r, r; names.append(f'Test listing {n:02}')
    print('put 30 listings', flush=True)
    gui = start(BIN / 'neroshop', cwd=BIN, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, errors='replace')
    def read():
        with open(OUT / 'gui.log', 'w') as log:
            for line in gui.stdout:
                log.write(line); log.flush()
                if 'PROBE {' in line: state.clear(); state.update(json.loads(line[line.index('PROBE ') + 6:]))
    threading.Thread(target=read, daemon=True).start()
    check('all 30 listings are loaded', wait(lambda s: s['total'] == 30, 150)); shot('page1.png')
    check('page 1 of 3, 12 listings, bar shown', (state['page'], state['pages'], state['count'], state['bar']) == (0, 3, 12, True))
    check('Previous is disabled on page 1', not state['prevOn'] and state['nextOn']); first = state['names']
    click('next'); check('click on Next: page 2', wait(lambda s: s['page'] == 1) and state['count'] == 12 and state['text'] == '2'); second = state['names']; shot('page2.png')
    click('next'); check('click on Next: page 3', wait(lambda s: s['page'] == 2) and state['count'] == 6 and not state['nextOn']); third = state['names']; shot('page3.png')
    check('the three pages are the 30 listings, none twice', sorted(first + second + third) == names)
    click('prev'); check('click on Previous: page 2 again', wait(lambda s: s['page'] == 1) and state['names'] == second)
    for typed, page in (('1', 0), ('99', 2), ('2', 1)):
        click('field'); time.sleep(.3); x('key', 'ctrl+a'); x('type', typed); x('key', 'Return')
        check(f'typing {typed} and Return: page {page + 1}', wait(lambda s: s['page'] == page and s['text'] == str(page + 1)))
    shot('typed.png')
    def scroll_down():
        x('mousemove', '--sync', *state['viewAt'])
        for _ in range(60):
            if state['atEnd']: break
            x('click', '--repeat', '3', '--delay', '50', 5); time.sleep(.7)
        return state['atEnd']
    def info(): print('INFO', {k: state[k] for k in ('view', 'page', 'count', 'viewH', 'contentH', 'atStart', 'atEnd')}, flush=True)
    def views(label):
        info(); check(label + ': scrolling reaches the last listing of page 2', scroll_down()); info(); shot(label + '-page2-end.png')
        click('next'); check(label + ': Next goes to page 3, scrolled back to the top', wait(lambda s: s['page'] == 2 and s['atStart']) and state['count'] == 6); info()
        click('prev'); check(label + ': Previous goes to page 2, at the top', wait(lambda s: s['page'] == 1 and s['atStart']) and state['names'] == second)
        shot(label + '-page2-top.png')
    check('grid view is the view under test', state['view'] == 'grid'); views('grid')
    x('mousemove', '--sync', 532, 118); time.sleep(.3); x('click', 1)
    check('list view toggle: same page 2', wait(lambda s: s['view'] == 'list') and state['page'] == 1 and state['names'] == second); views('list')
    log = (OUT / 'gui.log').read_text()
    bad = [l for l in log.splitlines() if re.search(r'(CatalogPage|CatalogGrid|CatalogList|PaginationBar|main)\.qml.*(Error|loop)|ListingsModel.*[Ee]rror', l)]
    check('no QML errors from the catalog page or the bar', not bad); print('\n'.join(bad[:10]))
    check('the GUI is still running', gui.poll() is None)

try: main()
except Exception as e:
    fails += 1; print('FAIL', repr(e), flush=True)
    try: shot('failed.png')
    except Exception: pass
finally:
    for p in reversed(procs):
        p.terminate()
        try: p.wait(20)
        except sp.TimeoutExpired: p.kill()
    for f in ('daemon.log', 'gui.log'):
        if fails and (OUT / f).exists(): print('=====', f); print((OUT / f).read_text(errors='replace')[-5000:])
    print(fails, 'failed'); sys.exit(1 if fails else 0)
