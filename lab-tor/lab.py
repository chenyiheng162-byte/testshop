"""neroshopd on the real Tor network, every daemon in its own container with its own Tor.
1. public: a fresh daemon, unmodified binary: does the project's own seed node answer?
2. our own seed (the compiled-in seed address is replaced in a copy of the binary), then nodes a and b, both fresh: do they find each other?
3. node c, started later, while a and b are already reachable: does it find a?
Whether a seed is online is checked with a separate Tor (probe.py), so that an offline seed is not mistaken for a bug.
The default build has AddressSanitizer, which refuses to start under stdbuf (LD_PRELOAD). A terminal (-t) gives line buffering instead.
usage: lab.py NEROSHOPD OUT_DIR [public]"""
import subprocess as sp, pathlib, sys, time, re, os, threading
exe,out=pathlib.Path(sys.argv[1]).resolve(),pathlib.Path(sys.argv[2]).resolve(); out.mkdir(parents=True,exist_ok=True)
SEED=b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'; T0=time.time()
say=lambda *a: print(f'{time.time()-T0:6.0f}s',*a,flush=True)
run=lambda *c: sp.run([str(x) for x in c],capture_output=True,text=True,errors='replace')
clean=lambda s: re.sub(r'\x1b\[[0-9;]*m','',s).replace('\r','')
os.chmod(exe,0o755)
sp.run(['docker','build','-t','lab',str(pathlib.Path(__file__).parent)],check=True)
def start(name,binary):
    os.chmod(binary,0o755)
    r=run('docker','run','-d','-t','--init','--user','n','--name',name,'-v',f'home-{name}:/home/n','-v',f'{binary}:/neroshopd:ro','lab','/neroshopd','--network','tor'); assert r.returncode==0,r.stderr
    say('start',name); time.sleep(8); st=alive(name)
    if st=='exited 132': sys.exit('NO RESULT: the binary was built for another CPU (SIGILL)')
    assert st.startswith('running'),(name,st,log(name)[-3000:])
    return name
def log(n): r=run('docker','logs',n); return clean(r.stdout+r.stderr)
def alive(n): return run('docker','inspect','-f','{{.State.Status}} {{.State.ExitCode}}',n).stdout.strip()
def wait(f,sec):
    end=time.time()+sec
    while time.time()<end:
        if f(): return True
        time.sleep(2)
    return False
def onion(n):
    r=run('docker','exec',n,'cat','/home/n/.config/neroshop/tor/hidden_service/hostname').stdout.strip()
    return r if len(r)==62 else ''
def added(n,addr): return f'{addr} added to routing table' in log(n)
def probe(addr,sec):
    r=run('docker','exec','probe','python3','/probe.py',addr,'50881',sec); print(r.stdout+r.stderr,end='',flush=True); return r.returncode==0
def interesting(n,k=25): print(f'---- {n}: {alive(n)}'); print('\n'.join([l[:200] for l in log(n).splitlines() if re.search(r'RECEIVED|SENT|join|Join|Timeout|SOCKS5|added to|Bootstrapped (0|50|100)|ERROR|Sanitizer|terminate|what\(\)',l)][-k:]),flush=True)
def public():
    t=time.time(); res={}
    other='testkdb44e3v5bh2svemcwnghh4ns372yzyzmqke65kahryoqb565pid.onion'; say('RESULT first address in BOOTSTRAP_TOR_NODES reachable for a separate Tor:',probe(other,120))
    th=threading.Thread(target=lambda:res.update(online=probe(SEED.decode(),600)),daemon=True); th.start()
    p=start('node-public',exe); got=wait(lambda:f'RECEIVED from {SEED.decode()}' in log(p),600); th.join(200)
    say('RESULT public seed node reachable for a separate Tor:',res.get('online')); say('RESULT public seed node answered a fresh node:',got,f'after {time.time()-t:.0f}s'); interesting(p)
def seed():
    """two fresh nodes and the project's own seed node, unmodified binary"""
    s=SEED.decode(); say('system:',run('docker','exec','probe','sh','-c','. /etc/os-release; echo $PRETTY_NAME $(uname -m); tor --version|head -1').stdout.replace('\n',' | '))
    b=start('node-b',exe); c=start('node-c',exe); t=time.time(); first={}; peer={}
    def done():
        for n in (b,c):
            l=log(n)
            if f'RECEIVED from {s}' in l: first.setdefault(n,round(time.time()-t))
            if 'added to routing table' in l: peer.setdefault(n,round(time.time()-t))
        return len(first)==2 and len(peer)==2
    threading.Thread(target=lambda:say('RESULT seed node reachable for a separate Tor:',probe(s,60)),daemon=True).start()
    wait(done,480); time.sleep(30); done()
    for n in (b,c):
        l=log(n); j=l.count('Joining neroshop network'); f=l.count(f'failed to ping bootstrap node {s}')
        say('RESULT',n,onion(n),'| packet from the seed node after:',first.get(n),'s | joins:',j,'| joins without an answer from the seed node in time:',f,'| first peer after:',peer.get(n),'s | peers added:',l.count('added to routing table'),'|',alive(n))
    say('RESULT b and c found each other:',added(b,onion(c)) or added(c,onion(b)))
    for n in (b,c): print(f'---- raw log of {n}'); print('\n'.join(repr(x)[1:-1][:300] for x in log(n)[max(log(n).find('Node ID'),0):].splitlines()[:150]),flush=True)
def main():
    r=run('docker','run','--rm','-v',f'{exe}:/neroshopd:ro','lab','ldd','/neroshopd'); assert r.returncode==0 and 'not found' not in r.stdout,r.stdout+r.stderr
    r=run('docker','run','-d','--init','--user','n','--name','probe','lab','tor','--SocksPort','9060 ExtendedErrors','--DataDirectory','/tmp/t','--Log','notice stdout'); assert r.returncode==0,r.stderr
    assert wait(lambda:'Bootstrapped 100%' in log('probe'),300),log('probe'); say('Tor works on this machine')
    if sys.argv[3:] and sys.argv[3].startswith('public'): return public()
    if sys.argv[3:] and sys.argv[3].startswith('seed'): return seed()
    s=start('node-seed',exe); assert wait(lambda:onion(s),120),(alive(s),log(s)[-3000:])
    addr=onion(s); raw=exe.read_bytes(); assert raw.count(SEED)>=1
    lab=out.parent/'neroshopd-lab'; lab.write_bytes(raw.replace(SEED,addr.encode())); os.chmod(lab,0o755)
    run('docker','stop','-t','20',s); run('docker','rm',s); start(s,lab); say('seed of this test:',addr)  # same home volume, so same onion
    assert wait(lambda:'Listening on 127.0.0.1:50881' in log(s),120),(alive(s),log(s)[-3000:])
    ok=probe(addr,900); say('our seed is reachable:',ok); assert ok
    a=start('node-a',lab); b=start('node-b',lab); t=time.time()
    ok=wait(lambda:onion(a) and onion(b) and (added(b,onion(a)) or added(a,onion(b))),900); d=time.time()-t; time.sleep(30)
    say('RESULT fresh nodes a and b found each other:',ok,f'after {d:.0f}s | a has b: {added(a,onion(b))}, b has a: {added(b,onion(a))}')
    up=probe(onion(a),600) and probe(onion(b),600); say('a and b are reachable for a separate Tor:',up)
    c=start('node-c',lab); t=time.time(); ok=wait(lambda:added(c,onion(a)) or added(c,onion(b)),600)
    say('RESULT later node c found a or b:',ok,f'after {time.time()-t:.0f}s')
    for n in (s,a,b,c): say(n,'container:',alive(n),'| ping timeouts:',log(n).count('send_ping: Timeout'),'| peers added:',log(n).count('added to routing table'))
    for n in (s,a,b,c): interesting(n)
try: main()
finally:
    for n in ('probe','node-public','node-seed','node-a','node-b','node-c'):
        t=log(n) if alive(n) else ''
        if t: (out/f'{n}.txt').write_text(t)
        run('docker','rm','-f',n); run('docker','volume','rm',f'home-{n}')
