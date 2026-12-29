"""python win.py {close|start} APP_DIR OUT_DIR {regtest|stagenet}   (throw-away Windows runner, administrator).

close: register a new account, let the wallet sync, close the window; repeat with the observer plugin, without any plugin
(posted window messages only) and with full page heap under a debugger.
start: open the program 20 times and record whether it reaches the daemon.
The programs cannot connect anywhere but loopback; the seed address is replaced by a random one."""
import base64, ctypes, ctypes.wintypes as wt, json, os, random, re, secrets, shutil, socket, subprocess as sp, sys, threading, time, urllib.request, traceback, winreg
from pathlib import Path

MODE, APP, OUT, NET = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve(), sys.argv[4]
OUT.mkdir(parents=True, exist_ok=True)
GDB = os.environ['GDB']
CFG = Path(os.environ['LOCALAPPDATA']) / 'neroshop'
DOCS = Path(os.environ['USERPROFILE']) / 'Documents' / 'neroshop'
PUBLIC_ONION = b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
NODE = '127.0.0.1:18081' if NET == 'regtest' else '127.0.0.1:38089'
STAGENET_NODE = ('node.monerodevs.org', 38089)
RESULT = {'mode': MODE, 'net': NET, 'runs': []}
traffic = {'bytes': 0, 'last': time.time()}
u = ctypes.WinDLL('user32', use_last_error=True)


def save():
    (OUT / 'result.json').write_text(json.dumps(RESULT, indent=1))


def public(*words):
    print('STEP', *words, flush=True)


def wait(f, seconds, step=.5):
    end = time.time() + seconds
    while True:
        value = f()
        if value:
            return value
        if time.time() > end:
            raise TimeoutError
        time.sleep(step)


# --- network: a private node, and nothing but loopback for the programs
def prepare():
    onion = (base64.b32encode(os.urandom(35)).decode().lower() + '.onion').encode()
    assert len(onion) == len(PUBLIC_ONION)
    for name in ('neroshop.exe', 'neroshopd.exe'):
        data = (APP / name).read_bytes()
        assert data.count(PUBLIC_ONION) or name == 'neroshop.exe'
        (APP / name).write_bytes(data.replace(PUBLIC_ONION, onion))
    for i, program in enumerate(APP.rglob('*.exe')):
        sp.run(['netsh', 'advfirewall', 'firewall', 'add', 'rule', f'name=ci-block-{i}', 'dir=out', 'action=block',
                f'program={program}', 'remoteip=0.0.0.0-126.255.255.255,128.0.0.0-255.255.255.255'], check=True,
               capture_output=True)


def rpc(method, params):
    body = json.dumps({'jsonrpc': '2.0', 'id': '0', 'method': method, 'params': params}).encode()
    request = urllib.request.Request('http://127.0.0.1:18081/json_rpc', body, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return json.load(reply)


def forward():
    server = socket.socket()
    server.bind(('127.0.0.1', 38089))
    server.listen(64)

    def pump(a, b):
        try:
            while data := a.recv(65536):
                traffic['bytes'] += len(data)
                traffic['last'] = time.time()
                b.sendall(data)
        except OSError:
            pass
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def accept():
        while True:
            client, _ = server.accept()
            try:
                node = socket.create_connection(STAGENET_NODE, 30)
                node.settimeout(None)
            except OSError:
                client.close()
                continue
            threading.Thread(target=pump, args=(client, node), daemon=True).start()
            threading.Thread(target=pump, args=(node, client), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()


def node(monerod):
    if NET == 'stagenet':
        return forward()
    sp.Popen([str(monerod), '--regtest', '--offline', '--fixed-difficulty', '1', '--non-interactive', '--no-zmq',
              '--data-dir', str(OUT.parent / 'chain'), '--rpc-bind-port', '18081', '--log-level', '0'],
             stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL)

    def up():
        try:
            return rpc('get_info', {})
        except OSError:
            return None
    wait(up, 120)
    address = '44AFFq5kSiGBoZ4NMDwYtN18obc8AemS33DBLWs3H7otXft3XjrpDtQGv7SqSsaBYBb98uNbr2VBBEt7f2wfn3RVGQBEP3A'
    for _ in range(20):
        rpc('generateblocks', {'amount_of_blocks': 10, 'wallet_address': address})


# --- processes and windows
def processes(pattern=r'^(neroshop|neroshopd|tor)\.exe'):
    text = sp.run(['tasklist'], capture_output=True, text=True, errors='replace').stdout
    return [line.split()[:2] for line in text.splitlines() if re.match(pattern, line, re.I)]


def clean():
    for name, pid in processes():
        sp.run(['taskkill', '/f', '/pid', pid], capture_output=True)
    wait(lambda: not processes(), 60)
    for folder in (CFG, DOCS):
        for _ in range(30):
            shutil.rmtree(folder, ignore_errors=True)
            if not folder.exists():
                break
            time.sleep(1)
    CFG.mkdir(parents=True)
    (CFG / 'neroshop.conf').write_text('[monero]\ndaemon\\node_type=0\ndaemon\\auto_sync=true\n'
                                       f'daemon\\last_selected_node={NODE}\n')
    (CFG / 'settings.json').write_text('{}')


def windows(pid):
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def visit(hwnd, _):
        owner = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(200)
            u.GetWindowTextW(hwnd, title, 200)
            rect = wt.RECT()
            u.GetClientRect(hwnd, ctypes.byref(rect))
            found.append((rect.right * rect.bottom, hwnd, title.value))
        return True
    u.EnumWindows(visit, 0)
    return sorted(found, key=lambda w: -w[0])


def place(hwnd):
    u.SetWindowPos(wt.HWND(hwnd), None, 0, 0, 1100, 760, 0x0004)


def post(hwnd, message, wparam, lparam):
    u.PostMessageW(wt.HWND(hwnd), message, wt.WPARAM(wparam), wt.LPARAM(lparam))


def click_at(hwnd, screen_x, screen_y):
    point = wt.POINT(screen_x, screen_y)
    u.ScreenToClient(wt.HWND(hwnd), ctypes.byref(point))
    where = (point.y << 16) | (point.x & 0xffff)
    post(hwnd, 0x200, 0, where)
    time.sleep(.1)
    post(hwnd, 0x201, 1, where)
    time.sleep(.1)
    post(hwnd, 0x202, 0, where)
    time.sleep(.8)


def type_text(hwnd, text):
    for c in text:
        post(hwnd, 0x102, ord(c), 1)
        time.sleep(.05)
    time.sleep(.3)


class Window:
    def __init__(self, label, plugin):
        self.label, self.plugin = label, plugin
        self.log = OUT / (label + '.out')
        env = dict(os.environ)
        env.pop('CROSS_TOKEN', None)
        env['QT_QUICK_BACKEND'] = 'software'  # the runner has no OpenGL 2, without this nothing is ever drawn
        command = [str(APP / 'neroshop.exe')]
        if plugin:
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0))
                port = s.getsockname()[1]
            self.token = secrets.token_hex(24)
            env.update(CROSS_TOKEN=self.token, CROSS_PORT=str(port), CROSS_MARK=str(OUT / (label + '.quit')))
            command += ['-plugin', 'cross', '-platform', 'windows:dialogs=none']
        with self.log.open('ab') as log:
            self.process = sp.Popen(command, env=env, cwd=APP, stdin=sp.DEVNULL, stdout=log, stderr=log)
        self.sock = None
        if plugin:
            def attach():
                assert self.process.poll() is None, 'window ended'
                try:
                    return socket.create_connection(('127.0.0.1', port), timeout=2)
                except OSError:
                    return None
            self.sock = wait(attach, 90)
            self.sock.settimeout(120)
            self.stream = self.sock.makefile('rb')

    def ask(self, op, **kw):
        self.sock.sendall((json.dumps(dict(kw, op=op, token=self.token)) + '\n').encode())
        raw = self.stream.readline(8 << 20)
        assert raw.endswith(b'\n'), 'observer disconnected'
        return json.loads(raw)

    def main(self):
        return wait(lambda: windows(self.process.pid), 60)[0][1]

    def one(self, seconds=95, **q):
        def found():
            items = [i for i in self.ask('find', **q).get('found', []) if i['enabled']]
            return items[0] if items else None
        return wait(found, seconds)

    def debugger(self, path):
        with path.open('wb') as out:
            return sp.Popen([GDB, '-p', str(self.process.pid), '-batch', '-ex', 'set pagination off',
                             '-ex', 'set print frame-arguments none', '-ex', 'continue', '-ex', 'bt 60',
                             '-ex', 'info sharedlibrary', '-ex', 'thread apply all bt 30'],
                            stdin=sp.DEVNULL, stdout=out, stderr=out)


FORM = [('click', 'newUserButton'), ('type', 'walletNameField', 'CiUser'), ('type', 'walletPasswordField', None),
        ('type', 'walletPasswordConfirmField', None), ('click', 'generateKeysButton'), ('click', 'walletPageNextButton'),
        ('type', 'optNameField', 'CiUser'), ('click', 'registerButton')]
positions = []  # Screen positions of each step, recorded with the plugin and replayed without it


def register(w, password):
    hwnd = w.main()
    place(hwnd)
    # without the focus the observer cannot type: a key event of our own allows the switch
    u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0); u.SetForegroundWindow(wt.HWND(hwnd))
    time.sleep(2)
    if w.plugin:
        positions.clear()
        w.one(id='loginButton')
        time.sleep(2)
        for step in FORM:
            w.at = step[1]
            item = w.one(id=step[1])
            if not item.get('whole'):
                w.ask('reveal', id=step[1])
                time.sleep(.6)
                item = w.one(id=step[1])
            positions.append((item['x'], item['y']))
            # the same posted messages as in the runs without the plugin, which only says where the controls are
            click_at(w.main(), item['x'], item['y'])
            if step[0] == 'type':
                type_text(w.main(), step[2] or password)
            time.sleep(4 if step[1] in ('generateKeysButton', 'walletPageNextButton') else 1)
            w.replies = getattr(w, 'replies', []) + [[step[1], item.get('whole')]]
        w.at = 'walletButton'
        w.one(id='walletButton', seconds=180)
    else:
        time.sleep(30)
        for step, (x, y) in zip(FORM, positions):
            hwnd = w.main()
            click_at(hwnd, x, y)
            if step[0] == 'type':
                type_text(hwnd, step[2] or password)
            time.sleep(4 if step[1] in ('generateKeysButton', 'walletPageNextButton') else 1)
        wait(lambda: list(DOCS.rglob('*.keys')), 60)
        time.sleep(15)


def synced(w):
    """Returns the seconds the first synchronisation took."""
    began = time.time()
    if w.plugin:
        def done():
            d = w.ask('dialog')
            if d.get('visible'):
                w.ask('click', type='Button', text='Close')
                return False
            s = w.ask('wallet')
            return s.get('connected') and s.get('synced') and s.get('daemon_synced')
        wait(done, 2700, 4)
    elif NET == 'regtest':
        time.sleep(90)
    else:
        wait(lambda: time.time() - began > 120 and time.time() - traffic['last'] > 60, 2700, 5)
    time.sleep(20)
    return round(time.time() - began)


def close(w):
    began = time.time()
    if w.plugin:
        if w.ask('dialog').get('visible'):
            w.ask('click', type='Button', text='Close')
            time.sleep(1)
        w.ask('close')
    else:
        titles = [t for _, _, t in windows(w.process.pid)]
        for _, hwnd, _ in windows(w.process.pid)[1:]:
            post(hwnd, 0x10, 0, 0)
        time.sleep(1)
        post(w.main(), 0x10, 0, 0)
    for attempt in range(12):
        try:
            code = w.process.wait(timeout=20)
            return {'exit': hex(code & 0xffffffff), 'seconds': round(time.time() - began, 1),
                    **({} if w.plugin else {'windows': titles})}
        except sp.TimeoutExpired:
            if not w.plugin:
                for _, hwnd, _ in windows(w.process.pid):
                    post(hwnd, 0x10, 0, 0)
    return {'exit': None, 'seconds': round(time.time() - began, 1), 'left': [t for _, _, t in windows(w.process.pid)]}


def page_heap(on):
    key = r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\neroshop.exe'
    if on:
        with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
            winreg.SetValueEx(k, 'GlobalFlag', 0, winreg.REG_DWORD, 0x02000000)
            winreg.SetValueEx(k, 'PageHeapFlags', 0, winreg.REG_DWORD, 3)
    else:
        try:
            winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, key)
        except FileNotFoundError:
            pass


def close_run(label, plugin, heap=False):
    row = {'label': label, 'plugin': plugin, 'page_heap': heap}
    RESULT['runs'].append(row)
    clean()
    debugger = None
    try:
        page_heap(heap)
        w = Window(label, plugin)
        stack = OUT / (label + '-stack.txt')
        debugger = w.debugger(stack)
        time.sleep(15)
        register(w, secrets.token_hex(10))
        row['registered'] = bool(list(DOCS.rglob('*.keys')))
        row['sync_seconds'] = synced(w)
        row['ended_before_close'] = w.process.poll()
        row.update(close(w) if w.process.poll() is None else {'exit': hex(w.process.returncode & 0xffffffff)})
    except BaseException as e:
        row['error'] = type(e).__name__ + ': ' + str(e)[:300]
        row['traceback'] = traceback.format_exc()[-900:]
        row['at'] = getattr(w, 'at', None)
        if w.plugin and w.process.poll() is None:
            row['clicks'] = getattr(w, 'replies', None)
            row['key_files'] = [f.name for f in DOCS.rglob('*.keys')]
            try:
                row['controls'] = {i: w.ask('find', id=i).get('found') for i in ('walletMessageArea', 'generateKeysButton', 'walletPageNextButton', 'walletNameField', 'seedMessageArea')}
                row['state'] = w.ask('state')
            except BaseException as x:
                row['find_error'] = str(x)[:200]
            try:
                (OUT / (label + '.png')).write_bytes(base64.b64decode(w.ask('shot')['png']))
                row['dialog'] = w.ask('dialog')
            except BaseException as x:
                row['shot_error'] = str(x)[:200]
        row['exit'] = None if w.process.poll() is None else hex(w.process.returncode & 0xffffffff)
    finally:
        page_heap(False)
        if debugger:
            try:
                debugger.wait(timeout=120)
            except sp.TimeoutExpired:
                debugger.kill()
            text = (OUT / (label + '-stack.txt')).read_text(errors='replace')
            row['debugger_stop'] = bool(re.search(r'received signal|Critical error', text))
    log = CFG / 'neroshop.log'
    if log.is_file():
        (OUT / (label + '.log')).write_bytes(log.read_bytes()[-200000:])
    public(label, 'ok' if row.get('exit') == '0x0' and not row.get('error') else 'FAIL')
    save()


def window_classes(pid):
    out = []
    for _, hwnd, title in windows(pid):
        name = ctypes.create_unicode_buffer(200)
        u.GetClassNameW(wt.HWND(hwnd), name, 200)
        out.append([title, name.value, hex(u.GetWindowLongW(wt.HWND(hwnd), -16) & 0xffffffff)])
    return out


def screen(path):
    sp.run(['powershell', '-c', 'Add-Type -AssemblyName System.Windows.Forms,System.Drawing; '
            '$r=[System.Windows.Forms.SystemInformation]::VirtualScreen; $b=New-Object System.Drawing.Bitmap $r.Width,$r.Height; '
            f'[System.Drawing.Graphics]::FromImage($b).CopyFromScreen($r.Location,[System.Drawing.Point]::Empty,$r.Size); $b.Save("{path}")'],
           timeout=60, capture_output=True)


def start_run(number, plugin=True):
    row = {'label': f'start-{number}' if plugin else f'plain-{number}'}
    RESULT['runs'].append(row)
    clean()
    began = time.time()
    w = None
    try:
        w = Window(row['label'], plugin)
        if plugin:
            w.one(id='loginButton', seconds=95)
        else:
            w.main()
            time.sleep(20)
        row['ready_seconds'] = round(time.time() - began, 1)
        time.sleep(2)
        row.update(close(w))
        if row['exit'] is None:  # What is still there
            row['classes'] = window_classes(w.process.pid)
            if plugin:
                try:
                    row['state'] = w.ask('state')
                except BaseException as x:
                    row['state'] = str(x)[:200]
            if number <= 2:
                screen(OUT / (row['label'] + '-screen.png'))
                with (OUT / (row['label'] + '-stack.txt')).open('wb') as out:
                    sp.run([GDB, '-p', str(w.process.pid), '-batch', '-ex', 'set pagination off', '-ex',
                            'set print frame-arguments none', '-ex', 'thread apply all bt 40', '-ex', 'detach'],
                           stdin=sp.DEVNULL, stdout=out, stderr=out, timeout=180)
    except BaseException as e:
        row['error'] = type(e).__name__ + ': ' + str(e)[:300]
        row['processes'] = processes()
        ports = sp.run(['netstat', '-ano'], capture_output=True, text=True).stdout.splitlines()
        row['ports'] = [line.strip() for line in ports if re.search(r':(50880|50881|9050|9150)\b', line)][:30]
        for name, pid in row['processes']:
            with (OUT / f"{row['label']}-{name}-{pid}-stack.txt").open('wb') as out:
                sp.run([GDB, '-p', pid, '-batch', '-ex', 'set pagination off', '-ex', 'set print frame-arguments none',
                        '-ex', 'thread apply all bt 40', '-ex', 'detach'], stdin=sp.DEVNULL, stdout=out, stderr=out,
                       timeout=180)
        log = CFG / 'neroshop.log'
        if log.is_file():
            (OUT / (row['label'] + '.log')).write_bytes(log.read_bytes()[-200000:])
    public(row['label'], 'ok' if 'ready_seconds' in row else 'FAIL')
    save()


u.SetProcessDPIAware()
ctypes.windll.kernel32.SetErrorMode(0x8003)
prepare()
if MODE == 'start':
    for n in range(1, 21):
        start_run(n)
    for n in range(1, 4):
        start_run(n, False)
elif MODE == 'heap':
    node(Path(os.environ['MONEROD']))
    clean()  # one registration with the plugin only records where to click
    w = Window('prime', True)
    register(w, secrets.token_hex(10))
    w.process.kill()
    w.process.wait(timeout=30)
    for n in range(1, 3):
        close_run(f'external-{n}', False)
    for n in range(1, 4):
        close_run(f'pageheap-{n}', False, True)
elif MODE == 'probe':
    node(Path(os.environ['MONEROD']))
    close_run('plugin-1', True)
else:
    node(Path(os.environ['MONEROD']))
    for n in range(1, 4):
        close_run(f'plugin-{n}', True)
        if positions:
            saved = list(positions)
        close_run(f'external-{n}', False)
    for n in range(1, 3):
        close_run(f'pageheap-{n}', False, True)
    close_run('pageheap-plugin', True, True)
clean()
