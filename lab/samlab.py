"""What does an i2pd peer do when the SAM client it talks to is restarted with the same key? No neroshop code.
A stays up, B is stopped for 20 s and started again. AGE = age of the A-B session when B stops. Each pair has its own two routers.
case name: POLICY-AGE   ping: B sends every 5 s after its restart, A only answers | once: B sends once (like Node::join()), A starts to send every 5 s when B is back
silent: B never sends first, A sends every 5 s when B is back | newkey: like ping, but B gets a new key | both: like silent, but A is restarted too
hb: one message, 300 s of silence, one message, AGE seconds, then B stops; then like ping | down130: like ping, but B is off for 130 s
f-*: at B's restart a third client with a new key (on another router) also starts to send to B every 5 s
usage: samlab.py CASE,CASE,... WATCH_SECONDS OUT"""
import json,os,pathlib,re,subprocess as sp,sys,threading,time
sys.argv,args=[sys.argv[0],'/tmp','x','x','D','1',sys.argv[3]],sys.argv[1:]
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE))
src=(HERE/'restart.py').read_text(); assert src.rstrip().endswith('\nmain()'); L={'__file__':str(HERE/'restart.py'),'__name__':'lab'}; exec(compile(src.rstrip()[:-6],'restart.py','exec'),L)
CASES,WATCH,OUT=args[0].split(','),int(args[1]),L['OUT']; OUT.mkdir(parents=True,exist_ok=True); L['N']=max(12,2*len(CASES)); L['LEVEL']='debug'
W=pathlib.Path('/tmp/sam'); W.mkdir(); RES=[]; say=L['say']
class P:
    def __init__(s,nm,i,key,mode,peer,port=50881): s.port=port; s.nm,s.i,s.key,s.mode,s.peer,s.runs=nm,i,W/key,mode,W/peer,[]
    def start(s,mode=None):
        ev=[]; s.runs.append(ev); s.t=time.time()
        s.p=sp.Popen(L['ns'](s.i,'python3','-u',HERE/'peer.py',s.nm,s.key,mode or s.mode,s.peer),env=dict(os.environ,PEERPORT=str(s.port)),stdout=sp.PIPE,stderr=sp.STDOUT,text=True)
        def rd():
            for l in s.p.stdout:
                try: ev.append(json.loads(l))
                except ValueError: ev.append(dict(t=time.time(),ev='text',m=l.strip()))
        threading.Thread(target=rd,daemon=True).start()
        if not L['until'](lambda: any(e['ev']=='ready' for e in ev),200): raise RuntimeError(f'{s.nm} no session: {ev[-3:]}')
        return next(e['t'] for e in ev if e['ev']=='ready')
    def stop(s): s.p.kill(); s.p.wait()
    def got(s,pre,run=-1,after=0): return [e['t'] for e in s.runs[run] if e['ev']=='got' and e['m'].startswith(pre) and e['t']>=after]
def one(k,case):
    pol,age=case.split('-')[-2:]; fresh=case.startswith('f-'); age=int(age); nm=f'{k}{case}'; r=dict(case=case,k=k); ps=[]
    try:
        a=P(f'A{k}',2*k,f'{k}a',{'silent':'idle5','once':'idle5','both':'idle5'}.get(pol,'echo'),f'{k}b.pub'); b=P(f'B{k}',2*k+1,f'{k}b','hb' if pol=='hb' else 'probe',f'{k}a.pub'); ps=[a,b]
        a.start(); time.sleep(5); b.start()
        if not L['until'](lambda: b.got('PONG'),240): raise RuntimeError('no contact before the restart')
        t1=b.got('PONG')[0]
        if pol=='hb': # AGE counts from the second heartbeat, 300 s after the first one
            if not L['until'](lambda: len(b.got('PONG'))>1,330): raise RuntimeError('no answer to the second heartbeat')
            t1=b.got('PONG')[1]
        time.sleep(max(0,t1+age-time.time())); b.stop(); r['age']=round(time.time()-t1); r['before']=[len(b.got('PONG')),len([e for e in b.runs[0] if e['ev']=='sent'])]
        if pol=='both': a.stop()
        time.sleep(130 if pol=='down130' else 20)
        if pol=='newkey': b.key.unlink(); pathlib.Path(str(b.key)+'.pub').unlink()
        if pol=='both': a.start()
        tr=b.start({'ping':'probe','hb':'probe','down130':'probe','newkey':'probe','once':'once'}.get(pol,'echo')); r['utc']=L['utc'](); pathlib.Path(str(a.key)+'.go').touch()
        if fresh: c=P(f'C{k}',2*((k+1)%len(CASES)),f'{k}c','probe',f'{k}b.pub',50882); ps.append(c); c.start() # that router's own peer has 50881
        time.sleep(max(0,tr+WATCH-time.time()))
        f=lambda x: round(x[0]-tr,1) if x else None
        r.update(B_first_datagram=f([e['t'] for e in b.runs[-1] if e['ev']=='got' and ' C' not in e['m']]),B_first_reply=f(b.got('PONG')),A_heard_B=f(a.got('PING',after=tr)),A_first_reply=f(a.got('PONG',after=tr)),
            B_got=len([e for e in b.runs[-1] if e['ev']=='got' and ' C' not in e['m']]),B_sent=len([e for e in b.runs[-1] if e['ev']=='sent']),A_sent=len([e for e in a.runs[-1] if e['ev']=='sent']),A_heard=len(a.got('PING',after=tr)))
        if fresh: r['C_first_reply_after_C_start']=round(c.got('PONG')[0]-c.runs[0][0]['t'],1) if c.got('PONG') else None
    except Exception as e: r['error']=repr(e)[:400]
    for p in ps:
        if hasattr(p,'p'): p.stop()
    (OUT/f'{nm}.json').write_text(json.dumps({p.nm:p.runs for p in ps})); RES.append(r); say('ROW',json.dumps(r))
L['up'](); ts=[threading.Thread(target=one,args=x) for x in enumerate(CASES)]
for t in ts: t.start(); time.sleep(.5)
for t in ts: t.join()
print('\n====')
for r in sorted(RES,key=lambda r:(r['case'],r['k'])): print('SUM',json.dumps(r))
keep=re.compile(r'Garlic: (?!Block|Datetime|Padding|Ack$|Options)|Datagram|Destination: |SAM: |LeaseSet')
for i in range(2*len(CASES)):
    with open(L['ROOT']/f'r{i}'/'i2pd.log',errors='replace') as f,open(OUT/f'i2pd-{i:02d}-{"AB"[i%2]}-{CASES[i//2]}.log','w') as o:
        for l in f:
            if keep.search(l): o.write(l)
sys.exit(any('error' in r for r in RES))
