"""Does a buyer see the listings of a seller? The real neroshopd on real i2pd routers in a private Docker network
(own network id, no way out, no reseeding). Every buyer and seller has its own router.
Usage: sudo python3 lab/lab.py BIN_DIR BUYER_BUILD SELLER_BUILD SCENARIOS LIMIT OUT_DIR     e.g. bin main new ABBCD 900 out
A  the seller is online first, then the buyer starts
B  the buyer is online first, then a seller with a listing from an earlier session comes online
C  both are online and the buyer has listing 1, then the seller adds listing 2
D  like C, but the seller restarts 20 s after adding listing 2
R  like D, and the buyer asks for listing 1 as soon as the seller is back, then every 20 s until it gets it (720 s at most)
S  like R, but the seller has been online for SLONG-20 s more when it is stopped (env, default 200, or a list with one number per network). 200 puts the restart on the seed's 300 s heartbeat
T  like R, but the buyer asks for the first time when the restarted seller has received a datagram
E  like D, but the seller stays offline for OFF seconds (env, default 1200)
A listing goes in through the daemon's IPC port, like from the GUI. "Seen" is the query of Backend::getListings() on the buyer's
database, followed by the same IPC "get". The only change to the programs: buyer and seller have our own seed node's address
in place of the built-in one. The seed node is an unchanged main build."""
import base64,datetime,hashlib,json,os,pathlib,pty,re,signal,sqlite3,subprocess as sp,sys,threading,time,uuid
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE)); import moneysig
IMG='purplei2p/i2pd@sha256:08846d92c2679a3cb0de761025ff34541f4181b1a0eb251a2e3375e359087e5b' # 3.0.0
BIN,VB,VS,SC,LIMIT,OUT=pathlib.Path(sys.argv[1]).resolve(),sys.argv[2],sys.argv[3],sys.argv[4],int(sys.argv[5]),pathlib.Path(sys.argv[6]).resolve()
SEED=os.environ.get('SEED_BUILD','main'); LEVEL=os.environ.get('I2PD_LOG','info'); OFF=int(os.environ.get('OFF','1200')); SLONG=[int(x) for x in os.environ.get('SLONG','200').split(',')]; FF=7; N=max(12,3*len(SC)); ROOT=pathlib.Path('/tmp/net'); PIDS={}; LOCK=threading.Lock()
utc=lambda: datetime.datetime.now(datetime.timezone.utc).strftime('%H:%M:%S')
def say(*a):
    with LOCK: print(utc(),*a,flush=True)
def run(*c,**k): return sp.run([str(x) for x in c],capture_output=True,text=True,**k)
ip=lambda i:f'10.77.0.{10+i}'; ANSI=re.compile(r'\x1b\[[0-9;]*m')
def ns(i,*c): return ['nsenter','-t',PIDS[i],'-n',*[str(x) for x in c]]
def until(f,sec,step=.5):
    e=time.time()+sec
    while True:
        r=f()
        if r: return r
        if time.time()>e: return None
        time.sleep(step)
def up():
    run('docker','network','create','--internal','--subnet','10.77.0.0/16','i2plab')
    for i in range(N):
        d=ROOT/f'r{i}'; d.mkdir(parents=True); (d/'i2pd.conf').write_text('nat = false\nreservedrange = false\n')
        r=run('docker','run','-d','--name',f'r{i}','--network','i2plab','--ip',ip(i),'--user','0','--entrypoint','/usr/local/bin/i2pd','-v',f'{d}:/data',IMG,
          '--datadir=/data','--conf=/data/i2pd.conf','--tunconf=/data/none','--log=file','--logfile=/data/i2pd.log','--loglevel='+LEVEL,'--netid=99',f'--host={ip(i)}','--ipv4','--bandwidth=X',*(['--floodfill'] if i<FF else []),
          '--reseed.threshold=0','--reseed.urls=https://127.0.0.1:1/','--reseed.yggurls=https://127.0.0.1:1/','--nettime.enabled=false','--ntcp2.port=12345','--ssu2.port=12345',
          '--http.enabled=false','--httpproxy.enabled=false','--socksproxy.enabled=false','--addressbook.enabled=false','--upnp.enabled=false',
          '--sam.enabled=true','--sam.address=127.0.0.1','--sam.port=7656','--sam.portudp=7655')
        assert r.returncode==0,r.stderr
    ri=lambda i: ROOT/f'r{i}'/'router.info'
    assert until(lambda: all(ri(i).exists() and ip(i).encode() in ri(i).read_bytes() for i in range(N)),180,2),'routers without an address'
    names=[f'r{i}' for i in range(N)]; run('docker','stop','-t','60',*names); ris=[ri(i).read_bytes() for i in range(N)]
    for i in range(N): # nobody to reseed from: every router gets the router infos of all others
        for j,b in enumerate(ris):
            if i==j: continue
            n=int.from_bytes(b[385:387],'big'); h=base64.b64encode(hashlib.sha256(b[:387+n]).digest(),b'-~').decode()
            q=ROOT/f'r{i}'/'netDb'/('r'+h[0]); q.mkdir(parents=True,exist_ok=True); (q/f'routerInfo-{h}.dat').write_bytes(b)
    run('docker','start',*names)
    for i in range(N): PIDS[i]=run('docker','inspect','-f','{{.State.Pid}}',f'r{i}').stdout.strip()
    sam=lambda i: ':1DE8 00000000:0000 0A' in run(*ns(i,'cat','/proc/net/tcp')).stdout
    if not until(lambda: all(sam(i) for i in range(N)),240,2): raise SystemExit('no SAM on '+str([i for i in range(N) if not sam(i)])+'\n'+(ROOT/'r0'/'i2pd.log').read_text(errors='replace')[-1500:])
    say(f'SAM is up on {N} routers'); time.sleep(60)
SEEDRE=re.compile(rb'[a-z2-7]{52}\.b32\.i2p')
class Node:
    """a neroshopd on router i with its own /home, so database and key survive a restart"""
    def __init__(s,name,i,build,seed=None):
        s.name,s.i,s.build,s.n,s.ipc=name,i,build,0,None; s.d=pathlib.Path('/tmp/nodes')/name; (s.d/'root').mkdir(parents=True)
        s.addr=None; s.db=s.d/'root/.config/neroshop/datastore/data.sqlite3'; s.logs=[]; s.use(seed)
    def use(s,seed):
        b=(BIN/f'neroshopd-{s.build}').read_bytes()
        if seed: b,n=SEEDRE.subn(seed.encode(),b); assert n>=1
        (s.d/'neroshopd').write_bytes(b); (s.d/'neroshopd').chmod(0o755)
    def start(s,ipc=True,fresh=False):
        if fresh: (s.d/'i2p.key').unlink(missing_ok=True) # a new address. main cannot start again with its old key on i2pd (fixed by #364)
        s.n+=1; s.log=OUT/f'{s.name}-{s.n}.log'; s.logs.append(s.log); s.log.touch(); m,f=pty.openpty(); s.t=time.time() # a terminal, or stdout is buffered in 4 KB blocks
        s.p=sp.Popen(ns(s.i,'unshare','-m','sh','-c',f'mount --bind {s.d} /home && cd /home && exec ./neroshopd --network=i2p'),stdout=f,stderr=sp.STDOUT,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0'))
        os.close(f); threading.Thread(target=s.copy,args=(m,s.log),daemon=True).start()
        say(s.name,f'start {s.n} ({s.build})')
        if not until(lambda: s.p.poll() is not None or 'Listening for I2P' in s.text(),240): raise RuntimeError(f'{s.name}: no session')
        s.alive(); a=until(lambda: re.search(r'Address: (\S+\.b32\.i2p)',s.text()),20).group(1); s.moved=s.addr not in (None,a); s.addr=a
        if ipc:
            s.ipc=sp.Popen(ns(s.i,'python3',HERE/'ipc.py'),stdin=sp.PIPE,stdout=sp.PIPE,text=True); assert 'ready' in s.ipc.stdout.readline(),'no IPC'
    def copy(s,m,log):
        with open(log,'wb',buffering=0) as o:
            while True:
                try: b=os.read(m,65536)
                except OSError: break
                if not b: break
                o.write(b)
        os.close(m)
    def alive(s):
        if s.p.poll() is not None: raise RuntimeError(f'{s.name} exited with {s.p.returncode}: '+re.sub(r'[A-Za-z0-9~-]{60,}={0,2}','...',s.text())[-300:])
    def text(s): return ANSI.sub('',s.log.read_text(errors='replace').replace('\r',''))
    def ask(s,**q): s.ipc.stdin.write(json.dumps(q)+'\n'); s.ipc.stdin.flush(); return json.loads(s.ipc.stdout.readline() or '{"error":"daemon gone"}')
    def knows(s,o): return f'{o.addr} added to routing table' in s.text()
    def stop(s):
        if s.p.poll() is None:
            if s.ipc: s.ipc.kill() # like closing the GUI: the daemon stops when its client is gone
            else: s.p.send_signal(signal.SIGINT)
            try: s.p.wait(12)
            except sp.TimeoutExpired: s.p.kill(); s.p.wait()
        if s.ipc: s.ipc.kill(); s.ipc.wait(); s.ipc=None
        say(s.name,'stopped')
    def list(s,key,n):
        """Seller::list_item(): the same fields and key as Serializer::serialize()"""
        i=str(uuid.uuid4()); v={'id':i,'seller_id':key.address,'quantity':3,'price':12.5,'currency':'USD','condition':'New','location':'Worldwide','date':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
          'signature':key.sign(i),'payment_methods':['Crypto'],'payment_coins':['Monero'],'payment_options':['Escrow'],'delivery_options':['Shipping'],
          'product':{'name':f'Lab listing {n}','description':'A listing of the lab, only in a private test network','category':'Miscellaneous'},'metadata':'listing'}
        v=json.dumps(v,sort_keys=True,separators=(',',':')); k=hashlib.sha3_256(v.encode()).hexdigest(); r=s.ask(q='put',key=k,value=v)
        if 'error' in r: raise RuntimeError(f'put refused: {r}')
        say(s.name,f'listed item {n}',k[:8]); return k,v
    def sees(s,k):
        try:
            c=sqlite3.connect(f'file:{s.db}?mode=ro',uri=True,timeout=5)
            try: return k in [r[0] for r in c.execute("SELECT DISTINCT key FROM mappings WHERE content = 'listing'")]
            finally: c.close()
        except sqlite3.OperationalError: return False
    def health(s): h=re.findall(r'health check completed in \d+ms, (\d+) failed, (\d+) succeeded',s.text()); return f'{len(h)} health checks, {sum(b!="0" and a=="0" for a,b in h)} ok'
def enter(node,seed,peer=None,tries=6):
    """main tries to join only once. If nobody noticed it (its first datagram was lost), start it again: that is a clean start for all"""
    for x in range(1,tries+1):
        node.start(fresh=True); met=lambda: seed.text().count(node.addr+' added to routing table') and (not peer or peer.knows(node) or node.knows(peer))
        if until(met,90): return x
        if peer and (peer.knows(node) or node.knows(peer)): return x
        node.stop(); time.sleep(15)
    raise RuntimeError(f'{node.name} never got into the network')
LINE=re.compile(r'\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]\s*\[?\w*\s*\]? ?(.*)')
WHAT=('RECEIVED from','SENT datagram','Ping RTT','send_ping: Timeout','join: ','added to routing table','PERIODIC health','removed from routing','send_get: Timeout','Listening for I2P','announce','retry','Sending MAP')
def stamps(n,since=None):
    '''seconds from the start of this process (or from `since`) at which the log lines of WHAT appear, first 6 and the total of each'''
    t=since or n.t; o={}
    for l in n.text().split('\n'):
        m=LINE.search(l)
        if not m: continue
        s=datetime.datetime.strptime(m[1],'%Y-%m-%d %H:%M:%S').replace(tzinfo=datetime.timezone.utc).timestamp()-t
        if s<-1: continue
        for w in WHAT:
            if w in m[2]: x=o.setdefault(w,[0]); x[0]+=1; len(x)<7 and x.append(round(s))
    return o
RES=[]
def one(k,sc):
    nm=f'{sc}{k}'; r=dict(net=nm,scenario=sc,buyer=VB,seller=VS); ns_=[]
    try:
        seed=Node(nm+'-seed',3*k,SEED); ns_=[seed]; seed.start(ipc=False); buyer=Node(nm+'-buyer',3*k+1,VB,seed.addr); seller=Node(nm+'-seller',3*k+2,VS,seed.addr); ns_=[seed,buyer,seller]; key=moneysig.Key()
        if sc=='B': # an earlier session of the seller, alone: its seed node does not exist
            seller.use('a'*51+'q.b32.i2p'); seller.start(); K=seller.list(key,1); time.sleep(8); seller.stop(); seller.use(seed.addr)
        time.sleep(20); first,second=(buyer,seller) if sc=='B' else (seller,buyer); enter(first,seed); 
        if sc!='B': K=seller.list(key,1)
        time.sleep(20); r['starts']=enter(second,seed,first); t0=second.t
        if sc in 'CDERST':
            if not until(lambda: buyer.sees(K[0]),LIMIT): raise RuntimeError('the buyer never got listing 1')
            r['item1']=round(time.time()-t0); time.sleep(10); K1=K; K=seller.list(key,2); t0=time.time()
            if sc in 'DE':
                time.sleep(20); r['seen_before_restart']=buyer.sees(K[0]); seller.stop(); time.sleep(OFF if sc=='E' else 20); seller.start(); t0=seller.t
            if sc in 'RST':
                time.sleep(SLONG[k%len(SLONG)] if sc=='S' else 20); r['seen_before_restart']=buyer.sees(K[0]); r['before']=stamps(seller); seller.stop(); time.sleep(20); seller.start(); t0=time.time(); r['same_address']=not seller.moved; tries=[]
                say(nm,'seller is back')
                while time.time()-t0<720:
                    buyer.alive(); seller.alive()
                    if sc!='T' or 'RECEIVED from' in seller.text():
                        a=round(time.time()-t0,1); g=buyer.ask(q='get',key=K1[0]); ok=g.get('value')==K1[1]; tries.append([a,'ok' if ok else str(g.get('error'))])
                        if ok: r['get_ok']=round(time.time()-t0,1); g=buyer.ask(q='get',key=K[0]); r['get2']='ok' if g.get('value')==K[1] else str(g.get('error')); break
                        time.sleep(max(0,20-(time.time()-t0-a)))
                    else: time.sleep(.5)
                time.sleep(20); r.update(tries=tries,still_listed=buyer.sees(K[0]),after=stamps(seller),buyer=stamps(buyer,t0),seed=stamps(seed,t0),buyer_knows_seller=buyer.knows(seller),seller_knows_buyer=seller.knows(buyer)); say('RESULT',json.dumps(r)); return
        say(nm,'waiting; buyer knows seller:',buyer.knows(seller),' seller knows buyer:',seller.knows(buyer))
        ok=until(lambda: (buyer.alive() or seller.alive() or buyer.sees(K[0])),LIMIT-(time.time()-t0)); t=time.time()-t0
        r.update(seen=bool(ok),seconds=round(t,1),buyer_knows_seller=buyer.knows(seller),seller_knows_buyer=seller.knows(buyer))
        g=buyer.ask(q='get',key=K[0]); r['get']='ok' if g.get('value')==K[1] else str(g.get('error')); r['health']=f'buyer {buyer.health()}, seller {seller.health()}'
        say('RESULT',json.dumps(r))
    except Exception as e: r['error']=repr(e)[:1800]; say('RESULT',json.dumps(r))
    finally:
        RES.append(r)
        for n in ns_:
            if hasattr(n,'p'): n.stop()
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    for v in {VB,VS,SEED}:
        h=run(BIN/f'neroshopd-{v}','--help'); 
        if h.returncode: raise SystemExit(f'neroshopd-{v} --help: {h.returncode} (-4 = SIGILL: this runner has another CPU than the build runner, NO RESULT)\n'+h.stderr[-500:])
    up(); ts=[threading.Thread(target=one,args=(k,s)) for k,s in enumerate(SC)]
    for t in ts: t.start(); time.sleep(2)
    for t in ts: t.join()
    for r in RES:
        if 'tries' in r: print('SUM',json.dumps(dict(build=VB,**{k:r[k] for k in ('net','get_ok','get2','tries','same_address','still_listed') if k in r},recv=r['after'].get('RECEIVED from'),rtt=r['after'].get('Ping RTT'),before=r['before'].get('RECEIVED from'))))
    print(f'\n==== buyer {VB}, seller {VS}, limit {LIMIT} s')
    for r in sorted(RES,key=lambda r:r['net']): print('ROW | '+' | '.join([r['scenario'],VB,VS,r['net'],'NO RESULT '+r['error'].split('\\n')[0][:120] if 'error' in r else f'get ok {r.get("get_ok")} tries {len(r["tries"])}' if 'tries' in r else f'seen after {r["seconds"]} s' if r['seen'] else f'NOT SEEN in {r["seconds"]:.0f} s',f'get {r.get("get")}',r.get('health','')]))
    (OUT/'results.json').write_text(json.dumps(RES,indent=1)); print(run('free','-m').stdout,run('uptime').stdout)
    for p in OUT.glob('*.log'): p.write_text(re.sub(r'[A-Za-z0-9~-]{300,}={0,2}',lambda m:m.group(0)[:12]+'...',p.read_text(errors='replace')))
    for i in range(3*len(SC)): (OUT/f'i2pd-r{i}.log').write_text((ROOT/f'r{i}'/'i2pd.log').read_text(errors='replace')[-600000:])
    sys.exit(1 if any('error' in r for r in RES) else 0)
main()
