# Windows: neroshopd is killed (its Tor is left alone) and started again at once, three times.
# Uses the helpers of win.py; run as: python win.py restart
def daemon(label):
    out = OUT / (label + '.out')
    with out.open('ab') as log:
        p = sp.Popen([str(APP / 'neroshopd.exe')], cwd=APP, stdin=sp.DEVNULL, stdout=log, stderr=log)
    return p, out


held = []  # neroshopd exits once its last client has gone, so the connection stays open


def listening():
    try:
        held.append(socket.create_connection(('127.0.0.1', 50880), timeout=1))
        return True
    except OSError:
        return False


def ports():
    lines = sp.run(['netstat', '-ano'], capture_output=True, text=True).stdout.splitlines()
    return [' '.join(x.split()[1:]) for x in lines if 'LISTENING' in x and re.search(r':(50880|50881|9052)\s', x)]


def state():
    return {'processes': processes(), 'listening': ports(),
            'hostnames': [str(f.relative_to(CFG)) for f in CFG.rglob('hostname')]}


def outcome(p, out, seconds=90):
    began = time.time()
    up = False
    while time.time() - began < seconds and p.poll() is None and not up:
        up = listening()
        if not up:
            time.sleep(1)
    took = round(time.time() - began, 1)
    time.sleep(5)
    text = out.read_text(errors='replace')
    return {'listening': up, 'seconds': took, 'exit': None if p.poll() is None else hex(p.poll() & 0xffffffff),
            'external_tor': 'External Tor detected' in text,
            'address': [a[:12] for a in re.findall(r'Address: *(\S*)', text)], 'tail': text[-600:]}


def restart_run(number):
    row = {'label': f'restart-{number}'}
    RESULT['runs'].append(row)
    clean()
    try:
        first, out = daemon(row['label'] + '-first')
        row['first'] = outcome(first, out)
        row['first'].update(pid=first.pid, **state())
        sp.run(['taskkill', '/f', '/pid', str(first.pid)], capture_output=True, check=True)
        first.wait(30)
        row['tor_left'] = [name for name, _ in processes(r'^tor\.exe')]
        held.clear()
        second, out = daemon(row['label'] + '-second')
        row['second'] = outcome(second, out)
        row['second'].update(pid=second.pid, at_once=state())
        time.sleep(30)
        row['second']['after_30_s'] = state()
        row['second']['exit_after_30_s'] = second.poll()
        log = CFG / 'neroshop.log'
        if log.is_file():
            (OUT / (row['label'] + '.log')).write_bytes(log.read_bytes()[-100000:])
    except BaseException as e:
        row['error'] = type(e).__name__ + ': ' + str(e)[:300]
    ok = row.get('second', {}).get('listening')
    public(row['label'], 'ok' if ok else 'FAIL')
    save()
