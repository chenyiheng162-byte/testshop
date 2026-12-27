#!/usr/bin/env python3
"""Lists items with photos through the real neroshop window: lab.py APP_DIR OUT_DIR (root, Linux, throw-away machine).

APP_DIR holds neroshopd, driver.so and three builds of the window: neroshop (nf/photos-1), neroshop-fix (with the
upright commit) and neroshop-main (mainline, for comparison). One seller and one seed node per run, each in its own
network namespace with no route out. SIMULATED: Tor (see ./tor). No Monero node, the wallets are new and empty."""
import datetime, hashlib, json, os, pathlib, pty, re, secrets, signal, socket, sqlite3, subprocess as sp, sys, threading, time, traceback

for name in [n for n in os.environ if n not in ('PATH', 'TERM')]: del os.environ[name]
os.environ['LANG'] = 'C.UTF-8'
APP, OUT = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
HERE = pathlib.Path(__file__).resolve().parent
LOOP, ROOT, PIC = pathlib.Path('/tmp/loop'), pathlib.Path('/srv/people'), pathlib.Path('/srv/photos')
SEED_ONION = 'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
R = {'checks': [], 'listings': {}, 'steps': []}
running, shots = [], [0]
(OUT / 'shots').mkdir(parents=True, exist_ok=True); LOOP.mkdir(exist_ok=True); PIC.mkdir(parents=True)

def say(*a): print(datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)
def need(ok, what):
    if not ok: raise RuntimeError(what)
    return ok
def check(who, what, ok, detail=''):
    R['checks'].append({'who': who, 'what': what, 'ok': bool(ok), 'detail': str(detail)[:600]}); say('CHECK', 'ok ' if ok else 'BAD', who, what, str(detail)[:600])
def until(f, sec, what, step=1):
    end = time.time() + sec
    while True:
        r = f()
        if r: return r
        need(time.time() < end, 'timeout: ' + what); time.sleep(step)
def start(cmd, log, env=None):
    p = sp.Popen([str(c) for c in cmd], stdin=sp.DEVNULL, stdout=open(OUT / log, 'ab'), stderr=sp.STDOUT, env={**os.environ, **(env or {})}, start_new_session=True)
    running.append(p); return p
def stop(p, sec=20):
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
        try: p.wait(sec)
        except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()

class Person:
    def __init__(s, name, screen=None, program='neroshop'):
        s.name, s.screen, s.program, s.sock, s.app, s.daemon = name, screen, program, None, None, None
        s.home = ROOT / name; s.cfg = s.home / 'root/.config/neroshop'; s.cfg.mkdir(parents=True); (s.home / 'root/run').mkdir(mode=0o700)
        sp.run(['ip', 'netns', 'add', name], check=True); sp.run(['ip', '-n', name, 'link', 'set', 'lo', 'up'], check=True)
        if screen:
            start(['Xvfb', screen, '-screen', '0', '1100x800x24', '-ac', '-nolisten', 'tcp'], 'x.log'); time.sleep(2)
            start(['openbox'], 'x.log', {'DISPLAY': screen})
            (s.cfg / 'settings.json').write_text('{}')
            (s.cfg / 'neroshop.conf').write_text('[monero]\ndaemon\\auto_sync=false\n')
    def cmd(s, *c): return ['ip', 'netns', 'exec', s.name, 'unshare', '-m', 'sh', '-c', f'mount --bind {s.home} /home && cd /home/root && exec "$@"', 'sh', *c]
    def env(s): return {'HOME': '/home/root', 'USER': 'root', 'LD_LIBRARY_PATH': str(APP), 'XDG_RUNTIME_DIR': '/home/root/run'}
    def start_daemon(s):
        m, f = pty.openpty(); log = OUT / f'{s.name}-daemon.log'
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
        def up():
            if s.daemon.poll() is not None: need(False, f'{s.name}: neroshopd exited: {log.read_bytes()[-800:]}')
            return log.exists() and b'.onion' in log.read_bytes() and s.listens(50881) and (not s.screen or s.listens(50880))
        until(up, 120, f'{s.name}: neroshopd does not listen')
    def listens(s, port): return f'127.0.0.1:{port} ' in sp.run(['ip', 'netns', 'exec', s.name, 'ss', '-Hltn'], capture_output=True, text=True).stdout.replace('0.0.0.0:', '127.0.0.1:')
    def open(s):
        path = LOOP / f'{s.name}-gui'; path.unlink(missing_ok=True)
        s.app = start(s.cmd('env', f'LD_PRELOAD={APP}/driver.so', f'CLICK_SOCKET={path}', APP / s.program), f'{s.name}-gui.log',
            {**s.env(), 'DISPLAY': s.screen, 'QT_QPA_PLATFORM': 'xcb', 'LIBGL_ALWAYS_SOFTWARE': '1', 'QT_LOGGING_RULES': 'qt.qml.connections=false'})
        def join():
            need(s.app.poll() is None, f'{s.name}: neroshop exited with {s.app.returncode}')
            try: s.sock = socket.socket(socket.AF_UNIX); s.sock.settimeout(120); s.sock.connect(str(path)); return True
            except OSError: return None
        until(join, 60, f'{s.name}: window did not open'); s.buf = b''
        s.wait(id='newUserButton')
    def ask(s, op, **q):
        s.sock.sendall((json.dumps({'op': op, **q}) + '\n').encode())
        while b'\n' not in s.buf:
            b = s.sock.recv(1 << 20); need(b, f'{s.name}: neroshop closed ({s.app.poll()})'); s.buf += b
        line, s.buf = s.buf.split(b'\n', 1); return json.loads(line)
    def find(s, **q): return s.ask('find', **q)['found']
    def texts(s): return list(dict.fromkeys(f['text'] for f in s.find(texts=True) if f['shown'] and len(f['text']) > 1))
    def wait(s, sec=60, enabled=False, **q):
        return until(lambda: (lambda r: r if len(r) > q.get('nth', 0) else None)([f for f in s.find(**q) if f['enabled'] or not enabled]), sec, f'{s.name}: {q} not on the screen')
    def reveal(s, **q):
        for _ in range(60):
            f = s.wait(**q)[q.get('nth', 0)]
            if f['whole'] and f['shown']:
                time.sleep(0.25); g = s.wait(**q)[q.get('nth', 0)]
                if g['y'] == f['y']: return g
                continue
            s.ask('wheel', x=185, y=400, delta=-120 if f['y'] > 380 else 120, **q); time.sleep(0.15)
        raise RuntimeError(f'{s.name}: cannot scroll to {q}')
    def click(s, sec=60, **q):
        s.wait(sec, enabled=True, **q); s.reveal(**q); r = s.ask('click', **q)
        need(r.get('ok'), f"{s.name}: click {q}: {r}"); time.sleep(0.4)
    def type(s, value, **q):
        s.wait(**q); s.reveal(**q); r = s.ask('type', value=value, **q); need(r.get('ok') and r['length'] == len(value), f'{s.name}: typing into {q}: {r}'); time.sleep(0.2)
    def shot(s, what):
        shots[0] += 1; name = f'{shots[0]:02}-{s.name}-{what}.png'; time.sleep(0.7)
        sp.run(['import', '-display', s.screen, '-window', 'root', str(OUT / 'shots' / name)], check=True, timeout=60)
        say(f'{s.name}: {what}'); R['steps'].append(name)
    def register(s):
        password = secrets.token_hex(12)
        s.click(id='newUserButton'); s.type(s.name.replace('-', ''), id='walletNameField')
        s.type(password, id='walletPasswordField'); s.type(password, id='walletPasswordConfirmField')
        s.click(id='generateKeysButton')
        words = until(lambda: [m[2] for f in s.find(texts=True) if (m := re.match(r'(\d+)\.   ([a-z]+)$', f['text']))], 60, 'no seed words')
        s.words = ' '.join(words)
        s.click(id='walletPageNextButton'); s.type(s.name.replace('-', ''), id='optNameField')
        s.click(id='registerButton'); s.wait(90, id='walletButton'); time.sleep(3); s.shot('registered')
    # --- the item window
    def new_item(s, item):
        if not s.find(id='productNameField'):
            s.click(id='shopButton'); s.click(text='Inventory', type='Button'); s.click(id='addProductButton')
        s.wait(id='productNameField')
        while (x := [f for f in s.find(id='removeImageButton') if f['enabled']]): s.click(id='removeImageButton')
        s.type(item, id='productNameField'); s.click(id='currencyBox'); time.sleep(1); s.click(text='XMR')
        s.type('0.5', id='productPriceField')
        for name in ('Multisig', 'Shipping'):
            if not s.reveal(text=name, type='CheckBox')['checked']: s.click(text=name, type='CheckBox')
        if not s.reveal(text='Standard', type='CheckBox')['checked']: s.click(text='Standard', type='CheckBox')
        s.type('A test item.', id='productDescriptionEdit')
    def choose(s, slot, photo, wait=2):
        s.reveal(id='listProductButton') # with Submit in view the whole button row is too
        time.sleep(0.5); r = s.ask('click', text='Choose File', type='Button', nth=slot); need(r.get('ok'), r); time.sleep(1.5)
        r = s.ask('file', value=f'/home/root/{photo}'); need(r.get('ok'), f'file dialog for slot {slot}, {photo}: {r} {s.find(text="Choose File", type="Button")[:3]}'); time.sleep(wait)
    def message(s):
        """the text of the message box, which is closed afterwards; None if there is none"""
        time.sleep(1)
        buttons = [(n, f) for n, f in enumerate(s.find(text='Close', type='Button')) if f['window_h'] == 250]
        if not buttons: return None
        text = ' | '.join(dict.fromkeys(f['text'] for f in s.find(type='TextArea') if f['window_h'] == 250))
        s.shot('message'); r = s.ask('click', text='Close', type='Button', nth=buttons[0][0]); need(r.get('ok'), r); time.sleep(0.8)
        return text
    def draft(s): return [s.find(id=i)[0]['text'] for i in ('productNameField', 'productPriceField', 'productDescriptionEdit')]
    def folders(s):
        d = s.cfg / 'datastore/listings'; return set(p.name for p in d.iterdir()) if d.exists() else set()
    def submit(s): s.click(id='listProductButton'); time.sleep(3)

def walk(v):
    if isinstance(v, dict):
        yield v
        for x in v.values(): yield from walk(x)
    elif isinstance(v, list):
        for x in v: yield from walk(x)
def record(item, people):
    """the listing as a node keeps it: (key, product object)"""
    for p in people:
        for db in p.cfg.rglob('*'):
            if not db.is_file() or db.open('rb').read(15) != b'SQLite format 3': continue
            c = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
            try: rows = c.execute('SELECT key, value FROM hash_table').fetchall()
            except sqlite3.OperationalError: rows = []
            finally: pass
            for key, value in rows:
                try: v = json.loads(value)
                except (ValueError, TypeError): continue
                for d in walk(v):
                    if d.get('name') == item and ('description' in d): c.close(); return key, d
            c.close()
    return None

def metadata(path):
    r = json.loads(sp.run(['exiftool', '-j', '-G1', '-a', '-n', str(path)], capture_output=True, text=True, check=True).stdout)[0]
    return {k: v for k, v in r.items() if re.match(r'(GPS|IFD0|ExifIFD|IFD1|XMP\S*):', k) or k.endswith(':Comment')}
def same_pixels(a, b):
    r = sp.run(['compare', '-metric', 'AE', str(a), str(b), 'null:'], capture_output=True, text=True); return r.returncode == 0, r.stderr.strip()

def inspect_listing(s, item, people, sources, label):
    """what was saved and published for this item, against the chosen files"""
    found = until(lambda: record(item, people), 30, f'{item}: no listing record')
    key, product = found; images = product.get('images', [])
    folder = s.cfg / 'datastore/listings' / key
    until(lambda: folder.exists() and len(list(folder.iterdir())) >= bool(images) + len(images), 15, f'{item}: files not saved') if sources else None
    time.sleep(1)
    files = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
    R['listings'][f'{s.name}: {label}'] = {'key': key, 'images': images, 'files': files}
    check(s.name, f'{label}: {len(sources)} photo(s) in the record', len(images) == len(sources), [(i.get('id'), i.get('name'), i.get('size')) for i in images])
    for n, (image, source) in enumerate(zip(images, sources)):
        path = folder / image['name']
        if not path.is_file(): check(s.name, f'{label}: photo {n} saved', False, f"{image['name']} missing, folder has {files}"); continue
        data = path.read_bytes(); step = image['piece_size']
        hashes = [hashlib.sha3_256(data[i:i + step]).hexdigest() for i in range(0, len(data), step)]
        check(s.name, f'{label}: photo {n} id, size and pieces match the saved file', image['id'] == n and image['size'] == len(data) and image['pieces'] == hashes,
              f"id {image['id']} size {image['size']}/{len(data)} pieces {len(image['pieces'])}/{len(hashes)} piece_size {step} name is content hash: {image['name'].split('.')[0] == hashlib.sha3_256(data).hexdigest()}")
        turned = PIC / source
        ok, detail = same_pixels(turned, path); check(s.name, f'{label}: photo {n} pixels equal {turned.name}', ok, detail)
        (OUT / 'stored').mkdir(exist_ok=True); (OUT / 'stored' / f'{s.name}-{label}-{n}{path.suffix}').write_bytes(data)
        left = metadata(path); check(s.name, f'{label}: photo {n} has no camera metadata', not left and b'TestPhone' not in data and b'Secret' not in data, left)
    thumb = folder / 'thumbnail.jpg'
    if thumb.is_file(): check(s.name, f'{label}: thumbnail has no camera metadata', not metadata(thumb), metadata(thumb))

def make_photos():
    def im(*a): sp.run(['convert', '-font', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', *map(str, a)], check=True)
    def tag(f, *a): sp.run(['exiftool', '-q', '-overwrite_original', '-n', *a, str(PIC / f)], check=True)
    camera = ['-GPSLatitude=48.8584', '-GPSLatitudeRef=N', '-GPSLongitude=2.2945', '-GPSLongitudeRef=E', '-Make=TestPhone', '-Model=TestPhone 12', '-DateTimeOriginal=2026:12:24 10:11:12', '-XMP:Creator=Secret Name', '-Comment=Secret comment']
    im('-size', '640x480', 'gradient:gold-navy', '-fill', 'white', '-pointsize', '72', '-gravity', 'center', '-annotate', '0', 'GPS PHOTO', '-quality', '90', PIC / 'gps.jpg'); tag('gps.jpg', *camera, '-Orientation=1')
    for n, colour in ((1, 'firebrick'), (2, 'forestgreen'), (3, 'royalblue')):
        im('-size', '500x400', f'xc:{colour}', '-fill', 'white', '-pointsize', '220', '-gravity', 'center', '-annotate', '0', str(n), PIC / f'p{n}.{"png" if n == 2 else "jpg"}')
    im('-size', '1600x1600', 'plasma:fractal', '-quality', '95', PIC / 'big.jpg')
    im('-size', '1601x1601', 'xc:orange', PIC / 'toowide.jpg')
    im('-size', '1400x1400', 'xc:gray', '+noise', 'Random', PIC / 'heavy.png')
    im('-size', '320x240', 'xc:purple', f'BMP3:{PIC / "bmp.jpg"}')
    (PIC / 'broken.jpg').write_bytes(b'this is not a picture')
    im('-size', '600x800', 'xc:khaki', '-fill', 'black', '-pointsize', '90', '-gravity', 'north', '-annotate', '0', 'TOP', '-gravity', 'center', '-annotate', '0', 'UPRIGHT', PIC / 'upright.png')
    # stored the way a phone held upright does it: pixels turned left, Orientation 6 says "turn right"
    im(PIC / 'upright.png', '-rotate', '-90', '-quality', '95', PIC / 'sideways.jpg'); tag('sideways.jpg', *camera, '-Orientation=6')
    im(PIC / 'sideways.jpg', '-auto-orient', PIC / 'turned.png')
    R['photos'] = {p.name: p.stat().st_size for p in sorted(PIC.iterdir())}
    need((PIC / 'big.jpg').stat().st_size <= 2097152 < (PIC / 'heavy.png').stat().st_size, f"sizes {R['photos']}")

# --- scenarios
def photos_branch(s, people):
    # 1: a photo with GPS and camera tags
    s.new_item('Item gps'); s.choose(0, 'gps.jpg'); s.reveal(id='listProductButton'); s.shot('gps-preview')
    s.submit(); m = s.message(); check(s.name, 'gps: listed, window closed', not s.find(id='productNameField') and m is None, m); s.shot('gps-listed')
    inspect_listing(s, 'Item gps', people, ['gps.jpg'], 'gps')
    # 2: Submit while the photo is still being read
    s.new_item('Item early'); before = s.folders()
    s.reveal(id='listProductButton'); s.click(text='Choose File', type='Button', nth=0); time.sleep(1.5)
    r = s.ask('file', value='/home/root/big.jpg', then={'id': 'listProductButton'}); need(r.get('ok'), r)
    m = s.message(); check(s.name, 'early submit: asked to wait', m and 'Wait for each photo' in m, m)
    check(s.name, 'early submit: nothing listed, draft kept', s.folders() == before and record('Item early', people) is None and s.draft()[0] == 'Item early', s.draft())
    time.sleep(3); s.reveal(id='listProductButton'); s.shot('early-ready'); s.submit()
    check(s.name, 'early submit: second Submit lists', not s.find(id='productNameField'), s.message())
    inspect_listing(s, 'Item early', people, ['big.jpg'], 'early')
    # 3: three photos, in order
    s.new_item('Item three')
    for n, f in enumerate(('p1.jpg', 'p2.png', 'p3.jpg')): s.choose(n, f)
    s.reveal(text='Choose File', type='Button', nth=0); s.shot('three-previews')
    s.submit()
    check(s.name, 'three: listed', not s.find(id='productNameField'), s.message()); s.shot('three-listed')
    inspect_listing(s, 'Item three', people, ['p1.jpg', 'p2.png', 'p3.jpg'], 'three')
    # 4: files that must be refused
    s.new_item('Item refused')
    for photo, label in (('toowide.jpg', '1601x1601'), ('heavy.png', 'over 2 MiB'), ('bmp.jpg', 'BMP named jpg'), ('broken.jpg', 'not a picture')):
        before = s.folders(); s.choose(0, photo, wait=3); m = s.message()
        check(s.name, f'refused {label}: message', m and 'Choose a valid PNG or JPEG' in m, m)
        check(s.name, f'refused {label}: draft kept, no preview, nothing listed', [s.draft()[0], float(s.draft()[1]), s.draft()[2]] == ['Item refused', 0.5, 'A test item.'] and not s.find(id='removeImageButton') and s.folders() == before, s.draft())
    s.reveal(id='listProductButton'); s.submit(); m = s.message(); check(s.name, 'refused: Submit without a photo does not list', m and s.find(id='productNameField') and record('Item refused', people) is None, m)
    s.choose(0, 'p1.jpg'); s.choose(1, 'heavy.png', wait=3); m = s.message(); check(s.name, 'refused in slot 2: message', m, m)
    s.reveal(text='Choose File', type='Button', nth=0); s.shot('draft-kept'); s.submit()
    check(s.name, 'refused in slot 2: the first photo alone is listed', not s.find(id='productNameField'), s.message())
    inspect_listing(s, 'Item refused', people, ['p1.jpg'], 'kept-draft')

def all_three(s):
    """last, since the photo row keeps its place once it has been scrolled: all three previews, not submitted"""
    s.new_item('Item view')
    for n, f in enumerate(('p1.jpg', 'p2.png', 'p3.jpg')): s.choose(n, f)
    s.reveal(id='listProductButton'); at = s.find(text='Choose File', type='Button')[1]
    s.ask("wheel", text="Choose File", type="Button", x=at["x"], y=at["y"] - 90, delta=0, dx=-120)
    time.sleep(1); s.shot('three-previews-scrolled')

def sideways(s, people, fixed):
    s.new_item('Item sideways'); s.choose(0, 'sideways.jpg'); s.reveal(id='listProductButton'); s.shot('sideways-preview'); s.submit()
    check(s.name, 'sideways: listed', not s.find(id='productNameField'), s.message()); s.shot('sideways-listed')
    if fixed:
        found = until(lambda: record('Item sideways', people), 30, 'no record'); folder = s.cfg / 'datastore/listings' / found[0]
        path = until(lambda: folder.exists() and (folder / found[1]['images'][0]['name']).is_file() and folder / found[1]['images'][0]['name'], 15, 'not saved')
        size = sp.run(['identify', '-format', '%wx%h', str(path)], capture_output=True, text=True).stdout
        r = sp.run(['compare', '-metric', 'RMSE', str(PIC / 'turned.png'), str(path), 'null:'], capture_output=True, text=True).stderr
        check(s.name, 'sideways: saved upright, without tags', size == '600x800' and not metadata(path), f'{size} rmse {r} {metadata(path)}')
        (OUT / 'stored').mkdir(exist_ok=True); (OUT / 'stored' / f'{s.name}-sideways.jpg').write_bytes(path.read_bytes())
    else:
        found = until(lambda: record('Item sideways', people), 30, 'no record'); folder = s.cfg / 'datastore/listings' / found[0]
        path = until(lambda: folder.exists() and (folder / found[1]['images'][0]['name']).is_file() and folder / found[1]['images'][0]['name'], 15, 'not saved')
        size = sp.run(['identify', '-format', '%wx%h', str(path)], capture_output=True, text=True).stdout
        check(s.name, 'sideways: saved upright', size == '600x800', f'{size} tags {metadata(path)}')

def mainline(s, people):
    """the same actions on mainline, for comparison. A BAD line here is mainline behaving badly"""
    s.new_item('Item gps main'); s.choose(0, 'gps.jpg'); s.reveal(id='listProductButton'); s.shot('gps-preview'); s.submit()
    check(s.name, 'gps: listed', not s.find(id='productNameField'), s.message())
    inspect_listing(s, 'Item gps main', people, ['gps.jpg'], 'gps')
    s.new_item('Item bmp main'); s.choose(0, 'bmp.jpg'); s.reveal(id='listProductButton'); s.shot('bmp-preview'); s.submit()
    m = s.message(); check(s.name, 'BMP named jpg: refused', s.find(id='productNameField'), m or 'it was listed')
    s.new_item('Item middle main'); s.choose(0, 'p1.jpg'); s.choose(1, 'broken.jpg'); s.reveal(text='Choose File', type='Button', nth=0); s.shot('broken-second'); s.submit()
    m = s.message(); found = record('Item middle main', people)
    check(s.name, 'broken second photo: the seller is told before the item is listed', m or not found, f"message {m}; listed with {len(found[1].get('images', [])) if found else 'nothing'} photo(s)")
    if s.find(id='productNameField'): s.click(id='cancelButton') if s.find(id='cancelButton') else s.click(text='Cancel', type='Button')
    # a first photo that is not loaded
    s.new_item('Item first main'); s.choose(0, 'broken.jpg'); s.reveal(id='listProductButton'); s.shot('broken-first'); s.submit(); s.shot('broken-first-submitted')
    m = s.message(); found = record('Item first main', people); still = bool(s.find(id='productNameField'))
    errors = [l for l in (OUT / f'{s.name}-gui.log').read_text(errors='replace').splitlines() if 'TypeError' in l]
    check(s.name, 'broken first photo: Submit is handled', not errors, f"window open: {still}; message: {m}; listed: {found is not None} with {len(found[1].get('images', [])) if found else 0} photo(s); log: {errors}")
    s.shot('after')

def main():
    make_photos()
    seed = Person('seed'); d = seed.cfg / 'tor/hidden_service'; d.mkdir(parents=True, mode=0o700); (d / 'hostname').write_text(SEED_ONION + '\n'); seed.start_daemon(); say('seed node runs')
    for n, (name, program, run) in enumerate((
            ('photos', 'neroshop', lambda s, p: (photos_branch(s, p), sideways(s, p, False), all_three(s))),
            ('fixed', 'neroshop-fix', lambda s, p: (photos_branch(s, p), sideways(s, p, True), all_three(s))),
            ('mainline', 'neroshop-main', lambda s, p: (sideways(s, p, False), mainline(s, p))))):
        s = Person(name, f':{11 + n}', program)
        try:
            for f in PIC.iterdir(): (s.home / 'root' / f.name).write_bytes(f.read_bytes())
            s.start_daemon(); s.open(); s.register(); run(s, (s, seed))
        except Exception as e:
            traceback.print_exc(); check(name, 'run finished', False, e)
            try: s.shot('at-failure'); say(name, 'screen:', [x[:120] for x in s.texts()][:80])
            except Exception as x: say(name, 'no picture:', x)
        finally:
            if s.app: stop(s.app)
            if s.daemon: stop(s.daemon)
        for f in OUT.glob('*.log'):
            if getattr(s, 'words', None) and s.words in f.read_text(errors='replace'): f.unlink()

try: main()
except BaseException as e: traceback.print_exc(); check('lab', 'run finished', False, e)
finally:
    for p in reversed(running):
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    (OUT / 'result.json').write_text(json.dumps(R, indent=1))
    bad = [c for c in R['checks'] if not c['ok'] and (c['who'] == 'fixed' or c['what'] == 'run finished')]
    say('RESULT', len(R['checks']), 'checks, bad:', [(c['who'], c['what']) for c in R['checks'] if not c['ok']])
sys.exit(bool(bad) or not R['checks'])
