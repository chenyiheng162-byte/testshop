"""Loopback lab for the "tell known peers" patch. Not Tor: a SOCKS5 proxy with a fixed delay that maps .onion names to
local ports, reads the frames that pass and can lose some of them.
usage: lab.py SCENARIO LABD OUT_DIR SOCKS_PORT [key=value ...]"""
import asyncio,collections,os,pathlib,random,re,shutil,signal,struct,subprocess,sys,time
SEED='k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'; PORT=int(os.environ.get('LABPORT','41000'))
which,exe,out,SOCKS=sys.argv[1],os.path.abspath(sys.argv[2]),pathlib.Path(sys.argv[3]).resolve(),int(sys.argv[4])
o=dict(a.split('=') for a in sys.argv[5:]); N=int(o.get('n',19)); K=int(o.get('k',200)); DELAY=float(o.get('delay',.05)); LOSS=float(o.get('loss',0)); HB=int(o.get('hb',40)); OLD=os.path.abspath(o['old']) if 'old' in o else exe
MAXFRAME=int(o.get('maxframe',0)); random.seed(int(o.get('seed',1)))
T0=time.time(); now=lambda:time.time()-T0
def say(*a): print(f'{now():7.1f}s',*a,flush=True)
name={SEED:'seed'}; DEAD=set(); HANG=float(o.get('hang',30)); ev=[] # (t, src, dst, kind, key, size, lost)
KEY=re.compile(rb'\n\x03key\x12@([0-9a-f]{64})')
async def pipe(r,w,dst):
    buf=b''; q=asyncio.Queue()
    async def writer():
        while True:
            t,b=await q.get()
            d=t-time.time()
            if d>0: await asyncio.sleep(d)
            if b is None: w.close(); return
            try: w.write(b); await w.drain()
            except OSError: pass
    wt=asyncio.create_task(writer())
    while True:
        try: b=await r.read(65536)
        except OSError: b=b''
        if not b: q.put_nowait((time.time()+DELAY,None)); break
        buf+=b
        while len(buf)>=4 and len(buf)>=4+(n:=struct.unpack('>I',buf[:4])[0]):
            f,buf=buf[:4+n],buf[4+n:]; src=name.get(f[4:60].decode()+'.onion','?'); m=KEY.search(f)
            kind='map' if b'\x03map' in f and m else 'ping' if b'\x04ping' in f else 'other'
            lost=kind=='map' and (random.random()<LOSS or (MAXFRAME and len(f)-62>MAXFRAME))
            if kind=='ping' and 'dropping' in o and src=='s1' and dst=='b0' and not any(e[1]=='s1' and e[2]=='b0' for e in ev): lost=True
            ev.append((now(),src,dst,kind,m and m[1].decode(),len(f),lost))
            if not lost: q.put_nowait((time.time()+DELAY,f))
    await wt
async def serve(r,w):
    try:
        await r.readexactly(3); w.write(b'\5\0'); h=await r.readexactly(5); host=(await r.readexactly(h[4])).decode(); port=int.from_bytes(await r.readexactly(2),'big')
        await asyncio.sleep(DELAY*2)
        if host in DEAD: await asyncio.sleep(HANG); w.write(b'\5\4\0\1'+bytes(6)); await w.drain(); w.close(); return
        try: r2,w2=await asyncio.open_connection('127.0.0.1',port)
        except OSError: w.write(b'\5\4\0\1'+bytes(6)); await w.drain(); w.close(); return
        w.write(b'\5\0\0\1'+bytes(6)); await asyncio.gather(pipe(r,w2,name.get(host,'?')),pipe(r2,w,'back'))
    except (OSError,asyncio.IncompleteReadError): w.close()
class D:
    all=[]
    def __init__(s,nm,x=exe,k=0,keep=False,**env):
        s.nm=nm; s.x=x; s.addr=SEED if nm=='seed' else (chr(97+(int(nm[1:]) if nm[0]=='b' else 24+int(nm[1:])%2)) if nm[0] in 'bs' else 'z')*56+'.onion'
        name[s.addr]=nm; s.d=out/nm; keep or shutil.rmtree(s.d,ignore_errors=True)
        h=s.d/'~/Library/Preferences/neroshop/tor/hidden_service_1'; h.mkdir(parents=True,exist_ok=True); (h/'hostname').write_text(s.addr+'\n')
        if k: env.update(LAB_LISTING=nm+'-item',LAB_COUNT=str(k))
        s.off=len(s.text()); s.p=subprocess.Popen([x,str(SOCKS)],cwd=s.d,stdout=open(s.d/'out.txt','ab'),stderr=subprocess.STDOUT,env=dict(os.environ,**env)); D.all.append(s)
    def text(s): f=s.d/'out.txt'; return f.read_text(errors='replace') if f.exists() else ''
    def last(s,rx,df=0): m=re.findall(rx,s.text()[s.off:]); return int(m[-1]) if m else df
    listings=property(lambda s:s.last(r'LAB listings (\d+)')); peers=property(lambda s:s.last(r'LAB peers (\d+)'))
    joined=property(lambda s:'LAB join returned' in s.text()[s.off:])
    async def stop(s,sec=30):
        t=time.time()
        if s.p.poll() is None:
            s.p.send_signal(signal.SIGCONT); s.p.send_signal(signal.SIGINT)
            while s.p.poll() is None and time.time()<t+sec: await asyncio.sleep(.05)
            if s.p.poll() is None: s.p.kill(); s.p.wait(); return f'KILLED after {sec}s'
        return f'exit {s.p.returncode} in {time.time()-t:.1f}s'
async def until(f,sec):
    e=time.time()+sec
    while time.time()<e:
        if f(): return True
        await asyncio.sleep(.1)
    return False
def maps(a,b=1e9,src=None): return [e for e in ev if a<=e[0]<b and e[3]=='map' and (src is None or e[1]==src)]
def summary(label,a,b=1e9,src=None):
    m=maps(a,b,src); pairs=collections.Counter((e[1],e[2],e[4]) for e in m)
    say(f'RESULT {label}: map={len(m)} repeats={len(m)-len(pairs)} bytes={sum(e[5] for e in m)} lost={sum(e[6] for e in m)} pings={sum(1 for e in ev if a<=e[0]<b and e[3]=="ping")} last_map_after={(m[-1][0]-a if m else 0):.1f}s')
async def peersup(ds,want,sec=60): 
    ok=await until(lambda:all(d.peers>=want and d.joined for d in ds),sec); say('peers',[d.peers for d in ds],'' if ok else 'NOT ALL')
async def main():
    srv=await asyncio.start_server(serve,'127.0.0.1',SOCKS); 
    import socket
    def free():
        k=socket.socket()
        try: k.bind(('',PORT)); return True
        except OSError: return False
        finally: k.close()
    assert await until(free,90),'port busy'
    seed=D('seed',exe,k=K) if which=='seed' else D('seed',OLD); ok=await until(lambda:'seed=1' in seed.text(),10); say('seed',ok); assert ok,'seed port busy'
    async def buyers(n,x=exe,k=0,gap=.6):
        l=[]
        for i in range(n): l.append(D(f'b{i}',x,k)); await asyncio.sleep(gap)
        return l
    try:
        if which=='seed':     # nodes keep arriving at one seed node, some go away without saying goodbye
            alive=[]; res=[]
            async def arrive(i):
                t=now(); d=D(f'b{i}',OLD,k=int(o.get('bk',3))); alive.append(d); ok=await until(lambda:d.joined,120); tj=now()-t
                got=await until(lambda:d.peers>=1,max(0,60-tj)) if i else True
                failed='failed to ping bootstrap' in d.text(); res.append((i,ok,round(tj,1),got,failed)); say(f'node {i}: join returned {ok} after {tj:.1f}s, has peers {got}, seed ping failed {failed}')
            tasks=[]; i=0
            for i in range(N):
                tasks.append(asyncio.create_task(arrive(i))); await asyncio.sleep(random.uniform(1,10))
                if i%4==3:
                    z=random.choice(alive[:-1]); alive.remove(z); DEAD.add(z.addr); z.p.kill(); say('gone',z.nm)
                if i==N//2:
                    for j in range(6): tasks.append(asyncio.create_task(arrive(N+j))); await asyncio.sleep(.4)
            await asyncio.gather(*tasks); js=sorted(r[2] for r in res)
            say(f'RESULT {len(res)} arrivals, {len(DEAD)} left: join returned {sum(r[1] for r in res)}/{len(res)}, has peers {sum(r[3] for r in res)}/{len(res)}, seed ping failed {sum(r[4] for r in res)}, join seconds median {js[len(js)//2]} max {js[-1]}')
            for wait in (10,120):
                await asyncio.sleep(wait); i=N+6+(wait>10); await arrive(i); r=res[-1]
                say(f'RESULT probe after {wait}s quiet: join {r[2]}s, has peers {r[3]}, seed ping failed {r[4]}, seed alive {seed.p.poll() is None}')
        if which=='add':      # N buyers online, a seller with K listings joins, later adds one
            bs=await buyers(N,OLD); await until(lambda:all(d.joined for d in bs),60); await asyncio.sleep(3); a=now(); s=D('s1',k=K); await until(lambda:s.joined or s.p.poll() is not None,600); say(f'RESULT join() returned after {now()-a:.1f}s, peers {s.peers}')
            ok=await until(lambda:all(b.listings>=K for b in bs),float(o.get('wait',600))); say(f'RESULT all {N} buyers have {K}:',ok,f'after {now()-a:.1f}s',sorted(b.listings for b in bs)); summary('first announcement',a)
            await asyncio.sleep(HB*1.2); a=now(); await asyncio.sleep(HB*2.2); summary(f'quiet, 2 heartbeats, nothing changed',a)
            for r in range(int(o.get('adds',1))):
                a=now(); (s.d/'new').write_text(f'late-{r}'); ok=await until(lambda:all(b.listings>=K+1+r for b in bs),HB*3+60); t=now()-a; await asyncio.sleep(HB*1.5); say(f'RESULT one listing added: all buyers have it:',ok,f'after {t:.1f}s'); summary('one listing added',a)
        if which=='bad':      # one listing that never arrives (maxframe) or random loss
            bs=await buyers(N,OLD); await until(lambda:all(d.joined for d in bs),60); a=now(); s=D('s1',k=K,**({'LAB_BIG':o['big']} if 'big' in o else {})); await until(lambda:s.joined,900)
            for i in range(int(o.get('rounds',5))): await asyncio.sleep(HB); summary(f'total after {now()-a:.0f}s',a); say('  buyers have',sorted(b.listings for b in bs))
        if which=='frozen':   # one of N buyers stops answering while the seller has something to tell it
            bs=await buyers(N,OLD); await until(lambda:all(d.joined for d in bs),60); s=D('s1',k=K); await until(lambda:all(b.listings>=K for b in bs),300); await asyncio.sleep(3)
            # it freezes just after it has answered the ping
            (s.d/'new').write_text('late-0'); z=bs[int(o.get('who',0))]; i0=len(ev); await until(lambda:any(e[3]=='map' and e[1]=='s1' and e[2]==z.nm for e in ev[i0:]),HB*3); z.p.send_signal(signal.SIGSTOP); a=now(); say('frozen',z.nm)
            await asyncio.sleep(float(o.get('wait',HB*4))); summary('while frozen',a,src='s1'); p=sorted(e[0] for e in ev if e[0]>=a and e[1]=='s1' and e[3]=='ping'); say('RESULT longest time without any ping from the seller',f'{max([y-x for x,y in zip([a]+p,p+[now()])]):.0f}s','maps to frozen',sum(e[2]==z.nm for e in maps(a,src='s1')),'listings elsewhere',[b.listings for b in bs if b is not z])
            say('RESULT seller shutdown:',await s.stop(int(o.get('limit',120))))
        if which=='midfreeze': # one of N buyers stops answering while the seller sends its first announcement
            bs=await buyers(N,OLD); await until(lambda:all(d.joined for d in bs),60); a0=now(); s=D('s1',k=K); z=bs[int(o.get('who',0))]
            await until(lambda:sum(e[3]=='map' and e[1]=='s1' and e[2]==z.nm for e in ev)>=10,60); z.p.send_signal(signal.SIGSTOP); a=now(); say('frozen',z.nm); rest=[b for b in bs if b is not z]
            ok=await until(lambda:all(b.listings>=K for b in rest),float(o.get('wait',300))); say(f'RESULT the other {len(rest)} have {K}:',ok,f'{now()-a:.1f}s after the freeze',[b.listings for b in rest])
            e2=a+HB*4; await asyncio.sleep(max(0,e2-now())); p=sorted(e[0] for e in ev if e[0]>=a and e[1]=='s1' and e[3]=='ping' and e[2]!=z.nm); say('RESULT longest time without a ping to anybody else',f'{max(y-x for x,y in zip([a]+p,p+[now()])):.0f}s','maps to frozen',sum(e[2]==z.nm for e in maps(a,src='s1')),'joined',s.joined)
            say('RESULT seller shutdown:',await s.stop(int(o.get('limit',120))))
        if which=='both':     # everybody has K listings and starts together
            a=now(); bs=await buyers(N,k=K,gap=float(o.get('gap',0.3))); ok=await until(lambda:all(b.listings>=K*N for b in bs),float(o.get('wait',300))); say(f'RESULT all have {K*N}:',ok,f'after {now()-a:.1f}s',sorted(b.listings for b in bs)); await asyncio.sleep(HB*2.5); summary('all together',a); a=now(); await asyncio.sleep(HB*2); summary('then 2 heartbeats',a); say('listings',sorted(b.listings for b in bs))
        if which=='restart':  # the seller restarts again and again
            bs=await buyers(N,OLD); await until(lambda:all(d.joined for d in bs),60); a=now(); s=D('s1',k=K); await until(lambda:all(b.listings>=K for b in bs),300)
            for i in range(int(o.get('times',5))): say('stop',await s.stop()); s=D('s1',keep=True); await until(lambda:s.joined,300); await asyncio.sleep(float(o.get('pause',15)))
            say([d.p.poll() for d in D.all]); summary('restarts',a,src='s1'); say('buyers have',[b.listings for b in bs])
        if which=='pool':     # the seller is there first with K listings, N buyers arrive at once
            a=now(); s=D('s1',k=K); await until(lambda:s.joined,60); a=now(); bs=await buyers(N,OLD,gap=float(o.get('gap',0))); ok=await until(lambda:all(b.listings>=K for b in bs),float(o.get('wait',300))); say(f'RESULT {N} buyers arrive together: all have {K}:',ok,f'after {now()-a:.1f}s',sorted(b.listings for b in bs)); summary('arrival',a); say('seller timeouts',s.text().count('Timeout')+s.text().count('No reply'))
    finally:
        r=[(d.nm,await_) for d,await_ in zip(D.all,await asyncio.gather(*[d.stop(int(o.get('limit',60))) for d in D.all]))]; say('exits',r)
        for d in D.all:
            m=re.findall(r'LAB endrows (\d+) distinct of (\d+)',d.text())
            if m and m[-1][0]!=m[-1][1]: say('RESULT duplicate rows in',d.nm,m[-1])
        import json; (out/'events.json').write_text(json.dumps(ev))
asyncio.run(main())
