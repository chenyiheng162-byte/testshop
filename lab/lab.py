"""Restart a node after its seed node was shut down. Real i2pd routers in a private Docker network (own network id, --internal, no reseed),
real neroshopd next to them. Usage: sudo python3 lab/lab.py net | run BINARY NAME OUT_DIR"""
import base64,datetime,hashlib,json,os,pathlib,pty,re,signal,shutil,subprocess as sp,sys,threading,time
IMG='purplei2p/i2pd@sha256:08846d92c2679a3cb0de761025ff34541f4181b1a0eb251a2e3375e359087e5b' # 3.0.0
N=12; FF=7; ROOT=pathlib.Path('/tmp/net'); LIMIT=300
utc=lambda: datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S')
def say(*a): print(utc(),*a,flush=True)
def run(*c,**k): return sp.run([str(x) for x in c],capture_output=True,text=True,**k)
ip=lambda i:f'10.77.0.{10+i}'; ANSI=re.compile(r'\x1b\[[0-9;]*m')
PIDS={}
def ns(i,*c): return ['nsenter','-t',PIDS[i],'-n',*[str(x) for x in c]]
def up():
    print(run('docker','network','create','--internal','--subnet','10.77.0.0/16','i2plab').stderr)
    for i in range(N):
        d=ROOT/f'r{i}'; d.mkdir(parents=True); (d/'none.conf').write_text('nat = false\nreservedrange = false\n')
        r=run('docker','run','-d','--name',f'r{i}','--network','i2plab','--ip',ip(i),'--user','0','--entrypoint','/usr/local/bin/i2pd','-v',f'{d}:/data',IMG,
          '--datadir=/data','--conf=/data/none.conf','--tunconf=/data/none','--log=file','--logfile=/data/i2pd.log','--loglevel=info','--netid=99',f'--host={ip(i)}','--ipv4','--bandwidth=X',*(['--floodfill'] if i<FF else []),
          '--reseed.threshold=0','--reseed.urls=https://127.0.0.1:1/','--reseed.yggurls=https://127.0.0.1:1/','--nettime.enabled=false','--ntcp2.port=12345','--ssu2.port=12345',
          '--http.enabled=false','--httpproxy.enabled=false','--socksproxy.enabled=false','--addressbook.enabled=false','--upnp.enabled=false',
          '--sam.enabled=true','--sam.address=127.0.0.1','--sam.port=7656','--sam.portudp=7655')
        assert r.returncode==0,r.stderr
    end=time.time()+120; ok=set()
    while len(ok)<N and time.time()<end:
        time.sleep(3); ok={i for i in range(N) if (f:=ROOT/f'r{i}'/'router.info').exists() and ip(i).encode() in f.read_bytes()}
    assert len(ok)==N,f'routers without an address: {set(range(N))-ok}'
    sp.run(['docker','stop','-t','60']+[f'r{i}' for i in range(N)],stdout=sp.DEVNULL)
    ris=[(ROOT/f'r{i}'/'router.info').read_bytes() for i in range(N)]
    for i in range(N):
        for j,b in enumerate(ris):
            if i==j: continue
            n=int.from_bytes(b[385:387],'big'); h=base64.b64encode(hashlib.sha256(b[:387+n]).digest()).decode().replace('+','-').replace('/','~')
            q=ROOT/f'r{i}'/'netDb'/('r'+h[0]); q.mkdir(parents=True,exist_ok=True); (q/f'routerInfo-{h}.dat').write_bytes(b)
    sp.run(['docker','start']+[f'r{i}' for i in range(N)],stdout=sp.DEVNULL)
    for i in range(N): PIDS[i]=run('docker','inspect','-f','{{.State.Pid}}',f'r{i}').stdout.strip()
    for i in range(N):
        for _ in range(40):
            if run(*ns(i,'bash','-c','</dev/tcp/127.0.0.1/7656')).returncode==0: break
            time.sleep(1)
        else: raise SystemExit(f'r{i}: no SAM\n'+(ROOT/f'r{i}'/'i2pd.log').read_text(errors='replace')[-2000:])
    say('SAM is up on every router')
GEN='''import socket
s=socket.create_connection(("127.0.0.1",7656),20); f=s.makefile("rw")
for c in ("HELLO VERSION MIN=3.1 MAX=3.1","DEST GENERATE SIGNATURE_TYPE=7"): f.write(c+"\\n"); f.flush(); r=f.readline()
print(r.split(" PRIV=")[1].split()[0],end="")'''
def newkey(i):
    k=run(*ns(i,'python3','-c',GEN)).stdout; assert len(k)>500
    d=base64.b64decode(k.replace('-','+').replace('~','/')); d=d[:387+int.from_bytes(d[385:387],'big')]
    return k,base64.b32encode(hashlib.sha256(d).digest()).decode().lower().rstrip('=')+'.b32.i2p'
class Node:
    """one neroshopd on router i. Its /home is its own directory, so the database and the key survive a restart"""
    def __init__(s,name,i,binary,out,seed=None):
        s.name,s.i,s.bin,s.out,s.n=name,i,binary,out,0; s.d=pathlib.Path('/tmp/nodes')/name; (s.d/'root').mkdir(parents=True)
        s.key,s.addr=newkey(i); (s.d/'i2p.key').write_text(s.key); s.seed=seed or s.addr
    def start(s):
        s.n+=1; s.log=s.out/f'{s.name}-{s.n}.log'; f=open(s.log,'wb',0); m,t=pty.openpty(); s.t=time.time() # a file would make neroshopd buffer its output
        s.p=sp.Popen(ns(s.i,'unshare','-m','sh','-c',f'mount --bind {s.d} /home && cd /home && exec {s.bin} --network=i2p'),stdout=t,stderr=t,env=dict(os.environ,LAB_SEED=s.seed,ASAN_OPTIONS='detect_leaks=0'))
        os.close(t); threading.Thread(target=s.copy,args=(m,f),daemon=True).start(); say('start',s.name,f'({s.n})'); return s
    def copy(s,m,f):
        try:
            while b:=os.read(m,65536): f.write(b)
        except OSError: pass
        os.close(m)
    def text(s): return ANSI.sub('',s.log.read_text(errors='replace'))
    def wait(s,what,limit):
        while time.time()-s.t<limit:
            if what in s.text(): return round(time.time()-s.t,1)
            if s.p.poll() is not None: raise RuntimeError(f'{s.name} exited with {s.p.returncode}'+(' SIGILL: this runner has another CPU than the build runner, NO RESULT' if s.p.returncode in (132,-4) else '')+'\n'+s.text()[-1500:])
            time.sleep(.2)
        return None
    def finds(s,peer,limit): return s.wait(f'{peer.addr} added to routing table',limit)
    def stop(s):
        if s.p.poll() is None:
            s.p.send_signal(signal.SIGINT)
            try: s.p.wait(10)
            except sp.TimeoutExpired: s.p.kill(); s.p.wait()
def rep(name,k,binary,out,res):
    """seed, bob and alice on three routers. Alice meets bob through the seed node. Then the seed node is shut down and alice restarted, three times"""
    try:
        seed=Node(f'seed{k}',4*k,binary,out); bob=Node(f'bob{k}',4*k+1,binary,out,seed.addr); alice=Node(f'alice{k}',4*k+2,binary,out,seed.addr)
        seed.start(); assert seed.wait('Listening for I2P',200),'seed has no session'; time.sleep(20)
        for x in range(1,6): # main tries only once and may be too early, start bob again until the seed node knows him
            bob.start(); bob.wait('Listening for I2P',200); t0=time.time()
            while time.time()-t0<60 and f'{bob.addr} added to routing table' not in seed.text(): time.sleep(.5)
            if f'{bob.addr} added to routing table' in seed.text(): break
            bob.stop(); time.sleep(15)
        else: raise RuntimeError('bob never reached the seed node')
        for x in range(1,6):
            alice.start(); t=alice.finds(bob,90)
            if t: break
            alice.stop(); time.sleep(15)
        else: raise RuntimeError('alice never found bob while the seed node was online')
        res.append((k,'seed node online',t)); say(name,k,'seed node online: alice finds bob after',t,f's (start {x})'); time.sleep(20)
        seed.stop(); say('seed node',k,'is down')
        for x in (1,2,3):
            alice.stop(); time.sleep(20); alice.start(); t=alice.finds(bob,LIMIT)
            res.append((k,f'seed node offline, restart {x}',t)); say(name,k,f'seed node offline, restart {x}: alice finds bob after',t,'s')
    except Exception as e: res.append((k,'INCOMPLETE',repr(e)[:1700])); say(name,k,'INCOMPLETE',e)
    finally:
        for x in ('seed','bob','alice'):
            if x in locals() and hasattr(locals()[x],'p'): locals()[x].stop()
def net():
    """can two SAM datagram sessions on different routers reach each other at all?"""
    src='''import socket,sys,time
u=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); u.bind(("127.0.0.1",0)); u.settimeout(1); s=socket.create_connection(("127.0.0.1",7656),200); f=s.makefile("rw")
def c(x): f.write(x+"\\n"); f.flush(); return f.readline()
c("HELLO VERSION MIN=3.1 MAX=3.1"); print(c("SESSION CREATE STYLE=DATAGRAM ID=x%s DESTINATION=%s PORT=%d HOST=127.0.0.1 i2cp.leaseSetEncType=4,0"%(sys.argv[1],sys.argv[2],u.getsockname()[1]))[:40],flush=True); t=time.time(); n=0
while time.time()-t<240:
    if len(sys.argv)>3: n+=1; u.sendto(("3.0 x%s %s\\nask %d"%(sys.argv[1],sys.argv[3],n)).encode(),("127.0.0.1",7655))
    try:
        while 1:
            h,m=u.recvfrom(9000)[0].split(b"\\n",1)
            if m[:3]==b"ask": u.sendto(b"3.0 x"+sys.argv[1].encode()+b" "+h.split()[0]+b"\\nre "+m,("127.0.0.1",7655))
            else: print("RESULT",m.decode(),round(time.time()-t,1),flush=True); sys.exit() if len(sys.argv)>3 else 0
    except socket.timeout: pass
'''
    k1,_=newkey(6); k2,b=newkey(8); p2=sp.Popen(ns(8,'python3','-c',src,'b',k2),stdout=sp.PIPE,text=True); time.sleep(40); r=run(*ns(6,'python3','-c',src,'a',k1,b)); print(r.stdout,r.stderr[-800:]); p2.kill(); print(p2.stdout.read())
    print((ROOT/'r6'/'i2pd.log').read_text(errors='replace')[-1500:]); return 'RESULT' in r.stdout
def main():
    up()
    if sys.argv[1]=='net': time.sleep(30); sys.exit(0 if net() else 1)
    binary,name,out=pathlib.Path(sys.argv[2]).resolve(),sys.argv[3],pathlib.Path(sys.argv[4]).resolve(); out.mkdir(parents=True,exist_ok=True)
    time.sleep(60); res=[]; ts=[threading.Thread(target=rep,args=(name,k,binary,out,res)) for k in range(3)]
    for t in ts: t.start(); time.sleep(1)
    for t in ts: t.join()
    print(f'\n==== {name}, limit {LIMIT} s'); bad=False
    for k,what,t in sorted(res,key=lambda r:r[:2]): bad|=what=='INCOMPLETE'; print(f'RESULT | {name} | network {k} | {what} | {str(t)+" s" if isinstance(t,float) else t or "not found"}')
    for p in out.glob('*.log'): p.write_text(re.sub(r'[A-Za-z0-9~-]{300,}={0,2}',lambda m:m.group(0)[:12]+'...',p.read_text(errors='replace')))
    sys.exit(1 if bad else 0)
main()
