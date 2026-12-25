"""main.cpp and main2.cpp from #330 on the public I2P network: two Java I2P routers, one per program, for less than an hour.
The routers relay nothing for others (router.maxParticipatingTunnels=0), are no floodfills, offer no proxies or services,
and only our own test datagrams (about 100 KB) go through them. Identities are created here and deleted at the end.
Usage: sudo python3 lab-public/lab.py JAVA_IMAGE BIN_DIR OUT_DIR HOLD_SECONDS"""
import pathlib,sys,signal
base=pathlib.Path(__file__).resolve().parent.parent; src=(base/'lab-daemon'/'lab.py').read_text()
assert src.rstrip().endswith('\nmain()'); exec(compile(src.rstrip()[:-len('main()')],'lab-daemon/lab.py','exec'))
DROP=('i2np.allowLocal','i2np.ipv4.firewalled','i2np.ipv6.firewalled','i2np.lastIPv6Firewalled','i2p.reseedURL','router.blocklist.enable','router.networkID',
      'router.reseedDisable','router.rejectStartupTime','router.sharePercentage','router.sybilFrequency','stat.full','i2np.bandwidth.','i2np.ntcp.port','i2np.udp.','time.sntpServerList')
def config(port):
    c=''.join(l for l in (ROUTER%'false').splitlines(True) if not l.startswith(DROP))
    for d in ('inbound','outbound'): c+=f'i2np.bandwidth.{d}KBytesPerSecond=64\ni2np.bandwidth.{d}BurstKBytesPerSecond=64\ni2np.bandwidth.{d}BurstKBytes=1280\n'
    return c+f'router.maxParticipatingTunnels=0\nrouter.sharePercentage=0\ni2np.ntcp.port={port}\ni2np.udp.port={port}\ni2np.udp.internalPort={port}\n'
WEBAPPS=''.join(f'webapps.{w}.startOnLoad=false\n' for w in ('i2psnark','susimail','susidns','imagegen','i2ptunnel','addressbook'))
GEN='''import socket
s=socket.create_connection(("127.0.0.1",7656),20); f=s.makefile("rw")
for c in ("HELLO VERSION MIN=3.1 MAX=3.3","DEST GENERATE SIGNATURE_TYPE=7"): f.write(c+"\\n"); f.flush(); r=f.readline()
print(r.split(" PRIV=")[1].split()[0],end="")'''
def newkey(i,path):
    k=run(*ns(i,'python3','-c',GEN)).stdout; assert len(k)>500; pathlib.Path(path).write_text(k)
    d=base64.b64decode(k.replace('-','+').replace('~','/')); d=d[:387+int.from_bytes(d[385:387],'big')]
    return base64.b32encode(hashlib.sha256(d).digest()).decode().lower().rstrip('=')+'.b32.i2p'
hide=lambda s: re.sub(r'[A-Za-z0-9~-]{400,}={0,2}',lambda m:m.group(0)[:12]+'...',s)
cs={}; bad=[]
def add(name,i,cmd,**k): cs[name]=Client(name,i,cmd,**k); return cs[name]
def result(ok,must,*a):
    say('PASS' if ok else ('FAIL' if must else 'INFO not ok'),*a)
    if must and not ok: bad.append(' '.join(map(str,a)))
def tick(sec,until=lambda: False):
    end=time.time()+sec
    while time.time()<end and not until():
        for c in cs.values(): c.check()
        time.sleep(5)
    return until()
def status(i):
    t=' '.join(re.sub('<[^>]+>',' ',page(i,'/xhr1.jsp?requestURI=/')).split()); m=re.search(r'(Active:?\s*\S+(?:\s*/\s*\S+)?\s*Fast:?\s*\S+)',t)
    n=re.search(r'Network:?\s*([A-Za-z ]{2,40})',t); say(f'r{i} console:',m.group(1) if m else '?','|',n.group(1).strip() if n else '?')
def main():
    try:
        body()
    finally:
        for c in cs.values():
            if c.p.poll() is None: c.p.terminate()
        time.sleep(3); sp.run(['docker','stop','-t','60','r0','r1'],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        for c in cs.values():
            s=hide(c.text()); c.log.write_text(s); (c.d/'i2p.key').unlink(missing_ok=True); print(f'\n==== {c.name} (r{c.i}) output'); print(s[-3500:])
        for i in (0,1):
            logs=hide(''.join(p.read_text(errors='replace') for p in sorted((ROOT/f'r{i}'/'logs').glob('log-router-*.txt'))))
            # only the SAM lines, nothing about other people's routers
            (OUT/f'r{i}-sam.log').write_text('\n'.join(l for l in logs.splitlines() if 'net.i2p.sam' in l and re.search(r'PING|PONG|pong|SESSION STATUS|Stopping|destroyed|respond',l)))
        for f in ('/tmp/a.key','/tmp/b.key'): pathlib.Path(f).unlink(missing_ok=True)
        shutil.rmtree(ROOT,ignore_errors=True); sp.run(['docker','rm','-f','r0','r1'],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        print('\n==== summary'); print('\n'.join('FAIL '+b for b in bad) or 'all required checks passed')
    sys.exit(1 if bad else 0)
def body():
    for i in (0,1):
        d=ROOT/f'r{i}'; (d/'clients.config.d').mkdir(parents=True); (d/'router.config').write_text(config(20000+int.from_bytes(os.urandom(2),'big')%20000))
        (d/'logger.config').write_text(LOGGER); (d/'webapps.config').write_text(WEBAPPS)
        for k,v in CLIENTS.items(): (d/'clients.config.d'/k).write_text(v)
        port=re.search(r'i2np.udp.port=(\d+)',(d/'router.config').read_text()).group(1)
        r=run('docker','run','-d','--name',f'r{i}','-e','JVM_XMX=512m','-e','IP_ADDR=127.0.0.1','-e',f'EXT_PORT={port}','-v',f'{d}:/i2p/.i2p',IMAGE); assert r.returncode==0,r.stderr
    for i in (0,1):
        for _ in range(60):
            if page(i,'/tunnels') and run(*ns(i,'bash','-c','</dev/tcp/127.0.0.1/7656')).returncode==0: break
            time.sleep(3)
        else: bad.append(f'r{i}: SAM did not come up'); return
    say('both routers run, reseeding'); time.sleep(240); [status(i) for i in (0,1)]
    # test program with an echo, it repeats lost datagrams; 8500 bytes at most to stay small
    e=add('echo',1,[BIN/'peer'])
    if not tick(900,lambda:'RESULT ready' in e.text() or e.p.poll() is not None) or e.p.poll() is not None: bad.append('no session on r1 within 15 minutes'); [status(i) for i in (0,1)]; return
    p=add('exchange',0,[BIN/'peer',re.search(r'RESULT ready (\S+)',e.text()).group(1),HOLD,9000])
    tick(1000,lambda:'RESULT round 1, 8502' in p.text() or p.p.poll() is not None); [status(i) for i in (0,1)]
    # the unchanged programs from the issue, wrong order: A looks for B before B runs
    ka,kb='/tmp/a.key','/tmp/b.key'; newkey(0,ka); b=newkey(1,kb)
    A=add('main-A',0,[BIN/'main'],env={'PEER_B':b},key=ka); tick(300,lambda:'My I2P address' in A.text() or A.p.poll() is not None); t=time.time(); tick(20)
    B=add('main2-B',1,[BIN/'main2'],key=kb); tick(300,lambda:'Hello from A to B!' in B.text() or A.p.poll() is not None)
    result('Hello from A to B!' in B.text(),False,f'main.cpp: its single datagram arrived, {time.time()-t:.0f} s after A started to look for B (no repeats, so it may get lost)')
    tick(max(HOLD,HOLD+420),lambda:p.p.poll() is not None and time.time()-B.t0>=HOLD if B.t0 else False); [status(i) for i in (0,1)]
    print('\n'.join(l for l in p.text().splitlines() if 'RESULT' in l))
    result(p.p.poll()==0,True,f'datagrams both ways, again after {HOLD} s idle in the same session')
    for c in (A,B,e):
        gone=[a for a,s in c.hist if not s['control_socket'] or (a>30 and not s['tunnels_page'])]; last=c.hist[-1][0] if c.hist else 0
        result(c.t0 and c.p.poll() is None and not gone and last>=min(HOLD,900)-60,True,f'{c.name}: SAM UDP Client in the console for {last} s, first missing {gone[:1] or "never"}')
main()
