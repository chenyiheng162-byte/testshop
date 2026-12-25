"""Java I2P and i2pd routers in one private Docker network (own network id, --internal, no reseed).
Usage: sudo python3 lab-mixed/lab.py JAVA_IMAGE BIN_DIR OUT_DIR HOLD_SECONDS
Reuses the helpers of lab-daemon/lab.py. BIN_DIR has old/{main,main2,peer} and new/{main,main2,peer}."""
import pathlib,sys
src=(pathlib.Path(__file__).resolve().parent.parent/'lab-daemon'/'lab.py').read_text()
assert src.rstrip().endswith('\nmain()'); exec(compile(src.rstrip()[:-len('main()')],'lab-daemon/lab.py','exec'))
I2PD={10:('3.0.0','purplei2p/i2pd@sha256:08846d92c2679a3cb0de761025ff34541f4181b1a0eb251a2e3375e359087e5b'),
      11:('3.0.0','purplei2p/i2pd@sha256:08846d92c2679a3cb0de761025ff34541f4181b1a0eb251a2e3375e359087e5b'),
      12:('2.56.0','purplei2p/i2pd@sha256:cbf305582d268aa5d0730bec0901de64c7674a4e0feb835708544628cd55930c')}
J=range(N); ALL=[*J,*I2PD]; ip=lambda i:f'10.77.0.{10+i}'
def start(i):
    d=ROOT/f'r{i}'
    if i in J:
        (d/'clients.config.d').mkdir(parents=True)
        (d/'router.config').write_text(ROUTER%('true' if i>=6 else 'false')); (d/'logger.config').write_text(LOGGER)
        for k,v in CLIENTS.items(): (d/'clients.config.d'/k).write_text(v)
        r=run('docker','run','-d','--name',f'r{i}','--network','i2plab','--ip',ip(i),'-e','JVM_XMX=384m','-e','IP_ADDR=127.0.0.1','-e','EXT_PORT=12345','-v',f'{d}:/i2p/.i2p',IMAGE)
    else:
        d.mkdir(parents=True); (d/'none.conf').write_text('nat = false\nreservedrange = false\n')
        r=run('docker','run','-d','--name',f'r{i}','--network','i2plab','--ip',ip(i),'--user','0','--entrypoint','/usr/local/bin/i2pd','-v',f'{d}:/data',I2PD[i][1],
          '--datadir=/data','--conf=/data/none.conf','--tunconf=/data/none','--log=file','--logfile=/data/i2pd.log','--loglevel=info','--netid=99',f'--host={ip(i)}','--ipv4','--bandwidth=X',
          '--reseed.threshold=0','--reseed.urls=https://127.0.0.1:1/','--reseed.yggurls=https://127.0.0.1:1/','--nettime.enabled=false','--ntcp2.port=12345','--ssu2.port=12345',
          '--http.enabled=false','--httpproxy.enabled=false','--socksproxy.enabled=false','--addressbook.enabled=false','--upnp.enabled=false',
          '--sam.enabled=true','--sam.address=127.0.0.1','--sam.port=7656','--sam.portudp=7655')
    assert r.returncode==0,r.stderr
def up():
    print(run('docker','network','create','--internal','--subnet','10.77.0.0/16','i2plab'))
    for i in ALL: start(i)
    ok=set(); end=time.time()+240
    while len(ok)<len(ALL) and time.time()<end:
        time.sleep(5)
        for i in ALL:
            f=ROOT/f'r{i}'/'router.info'
            if i not in ok and f.exists() and ip(i).encode() in f.read_bytes(): ok.add(i); say(f'r{i} has published an address')
    if len(ok)<len(ALL):
        say('routers without an address:',sorted(set(ALL)-ok))
        for i in set(ALL)-ok:
            print(run('docker','logs','--tail','20',f'r{i}')); f=ROOT/f'r{i}'/'i2pd.log'; print(f.read_text(errors='replace')[-3000:] if f.exists() else '')
        sys.exit(2)
    sp.run(['docker','stop','-t','60']+[f'r{i}' for i in ALL],stdout=sp.DEVNULL)
    ris={i:(ROOT/f'r{i}'/'router.info').read_bytes() for i in ALL}
    for i in ALL:
        for j in ALL:
            if i==j: continue
            b=ris[j]; n=int.from_bytes(b[385:387],'big'); h=base64.b64encode(hashlib.sha256(b[:387+n]).digest()).decode().replace('+','-').replace('/','~')
            q=ROOT/f'r{i}'/'netDb'/('r'+h[0]); q.mkdir(parents=True,exist_ok=True); (q/f'routerInfo-{h}.dat').write_bytes(b)
        shutil.rmtree(ROOT/f'r{i}'/'logs',ignore_errors=True)
    sp.run(['docker','start']+[f'r{i}' for i in ALL],stdout=sp.DEVNULL); say('all routers restarted with each other in the netDb')
    for i in ALL:
        for _ in range(60):
            if run(*ns(i,'bash','-c','</dev/tcp/127.0.0.1/7656')).returncode==0: break
            time.sleep(3)
        else: say(f'r{i}: SAM did not come up'); sys.exit(2)
    say('SAM is up on every router')
GEN='''import socket
s=socket.create_connection(("127.0.0.1",7656),20); f=s.makefile("rw")
for c in ("HELLO VERSION MIN=3.1 MAX=3.3","DEST GENERATE SIGNATURE_TYPE=7"): f.write(c+"\\n"); f.flush(); r=f.readline()
print(r.split(" PRIV=")[1].split()[0],end="")'''
def newkey(i,path):
    """an identity that no router has seen in a session yet, as in the case where peer B is not running"""
    k=run(*ns(i,'python3','-c',GEN)).stdout; assert len(k)>500; pathlib.Path(path).write_text(k)
    d=base64.b64decode(k.replace('-','+').replace('~','/')); d=d[:387+int.from_bytes(d[385:387],'big')]
    return base64.b32encode(hashlib.sha256(d).digest()).decode().lower().rstrip('=')+'.b32.i2p'
def main():
    up(); say('waiting 150 s for exploratory tunnels'); time.sleep(150)
    cs={}; late={}
    def add(name,i,cmd,**k): cs[name]=Client(name,i,cmd,**k); return cs[name]
    def wait(c,sec,what='SESSION STATUS RESULT=OK'):
        end=time.time()+sec
        while time.time()<end and what not in c.text() and c.p.poll() is None: time.sleep(1)
        return what in c.text()
    addr=lambda c: re.search(r'RESULT ready (\S+)',c.text()).group(1)
    ej=add('java-echo',5,[BIN/'new'/'peer']); ei=add('i2pd-echo',10,[BIN/'new'/'peer'])
    for c in (ej,ei): say(c.name,'ready:',wait(c,330,'RESULT ready'))
    time.sleep(30)
    ex=[add('java-to-i2pd',4,[BIN/'new'/'peer',addr(ei),HOLD]),
        add('i2pd-to-java',11,[BIN/'new'/'peer',addr(ej),HOLD]),
        add('i2pd-2.56.0-to-java',12,[BIN/'new'/'peer',addr(ej),HOLD])]
    # main.cpp from #330 with peer B started only after A has begun to look for it, Java I2P on both sides
    for v,a,b in (('old',0,1),('new',2,3)):
        key=f'/tmp/{v}.key'; late[v]=(b,key,newkey(b,key)); add(f'late-{v}-A',a,[BIN/v/'main'],env={'PEER_B':late[v][2]})
    for v in late:
        say(f'late-{v}-A ready:',wait(cs[f'late-{v}-A'],200,'My I2P address'))
    time.sleep(12)
    for v,(b,key,_) in late.items(): add(f'late-{v}-B',b,[BIN/v/'main2'],key=key)
    t=time.time()
    while time.time()-t<HOLD+600 and any(c.p.poll() is None for c in ex):
        for c in cs.values(): c.check()
        time.sleep(10)
    print('\n==== summary'); bad=0
    for c in ex:
        ok=c.p.poll()==0; bad+=not ok; say(f'{"PASS" if ok else "FAIL"} {c.name}: exit {c.p.poll()}')
        print('\n'.join(l for l in c.text().splitlines() if 'RESULT' in l))
    for v in late:
        a,b=cs[f'late-{v}-A'],cs[f'late-{v}-B']; got='Hello from A to B!' in b.text(); rc=a.p.poll()
        say(f'late peer, {v} client: A {"is running" if rc is None else f"exited with {rc}"}, B {"received" if got else "did not receive"} the message')
        if v=='new': bad+=not(got and rc is None)
    for c in cs.values():
        if c.p.poll() is None: c.p.terminate()
    time.sleep(5)
    hide=lambda s: re.sub(r'[A-Za-z0-9~-]{400,}={0,2}',lambda m:m.group(0)[:12]+'...',s)
    for i in sorted({c.i for c in cs.values()}):
        fs=[ROOT/f'r{i}'/'i2pd.log'] if i in I2PD else sorted((ROOT/f'r{i}'/'logs').glob('log-router-*.txt'))
        (OUT/f'r{i}-router.log').write_text(hide(''.join(p.read_text(errors='replace') for p in fs if p.exists())))
    for c in cs.values():
        s=hide(c.text()); c.log.write_text(s); (c.d/'i2p.key').unlink(missing_ok=True); print(f'\n==== {c.name} (r{c.i}) output'); print(s[-2500:])
    sys.exit(1 if bad else 0)
main()
