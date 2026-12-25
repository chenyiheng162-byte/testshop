"""How long does it take until datagrams get through again if only one side is restarted? Measures, does not judge.
Real routers, private Docker network (lab-mixed/lab.py). Usage: sudo SET=java python3 lab-restart/lab.py JAVA_IMAGE BIN_DIR OUT_DIR 0"""
import pathlib,sys,signal,threading,traceback
src=(pathlib.Path(__file__).resolve().parent.parent/'lab-mixed'/'lab.py').read_text()
assert src.rstrip().endswith('\nmain()')
base=pathlib.Path(__file__).resolve().parent.parent
__file__=str(base/'lab-mixed'/'lab.py'); exec(compile(src.rstrip()[:-len('main()')],'lab-mixed/lab.py','exec'))
hide=lambda s: re.sub(r'[A-Za-z0-9~-]{400,}={0,2}',lambda m:m.group(0)[:12]+'...',s)
cs={}; rows=[]; bad=[]; WINDOW=720; GAP={} # seconds between stopping B and starting it again, 3 if not listed
# what router A does with the lease set of B
LOGGER+='logger.record.net.i2p.router.message.OutboundClientMessageOneShotJob=DEBUG\n'
def add(name,i,cmd,**k): cs[name]=Client(name,i,cmd,**k); return cs[name]
def wait(c,sec,what='RESULT ready'):
    end=time.time()+sec
    while time.time()<end and what not in c.text() and c.p.poll() is None: time.sleep(.2)
    return what in c.text()
def stop(c): c.p.send_signal(signal.SIGINT); c.p.wait(20); time.sleep(.3)
addr=lambda c: re.search(r'RESULT ready (\S+)',c.text()).group(1)
answers=lambda c: [int(x) for x in re.findall(r'RESULT answer (\d+)',c.text())]
asked=lambda c: [int(x) for x in re.findall(r'RESULT ask (\d+)',c.text())]
def row(*a): rows.append(' | '.join(map(str,a))); say('ROW',rows[-1])
def recover(c,after,t,limit):
    """seconds from t until a question asked after number `after` is answered"""
    while time.time()-t<limit and c.p.poll() is None:
        if any(x>after for x in answers(c)): return round(time.time()-t)
        time.sleep(.5)
    return None
def pair(name,a,b,va='new',vb='new',env={}):
    ka,kb=f'/tmp/{name}-a.key',f'/tmp/{name}-b.key'; A_=newkey(a,ka); B_=newkey(b,kb)
    B=add(f'{name}-B1',b,[BIN/vb/'node','echo'],key=kb,env=env); assert wait(B,300),'B has no session'; time.sleep(15)
    A=add(f'{name}-A1',a,[BIN/va/'node','probe',B_,'3000'],key=ka); assert wait(A,300),'A has no session'
    t=time.time(); r=recover(A,0,t,240); assert r is not None,'never worked'; time.sleep(45)
    row(name,'before the restart',f'first answer after {r} s, {len(answers(A))} of {len(asked(A))} answered'); return A,B,A_,B_,ka,kb
def restart_b(name,b,B,kb,n,vb='new',env={},peer=None):
    stop(B); time.sleep(GAP.get(name,3)); B=add(f'{name}-B{n}',b,[BIN/vb/'node','echo',*([peer] if peer else [])],key=kb,env=env); assert wait(B,300),'B has no session again'; return B
def only_b(name,a,b,va='new',vb='new',env={},limit=WINDOW):
    A,B,A_,B_,ka,kb=pair(name,a,b,va,vb,env); last=asked(A)[-1]; B=restart_b(name,b,B,kb,2,vb,env); t=time.time(); r=recover(A,last,t,limit)
    row(name,'B restarted, A keeps asking every 5 s',f'answers again after {r} s' if r is not None else f'no answer for {round(time.time()-t)} s, A: {"running" if A.p.poll() is None else "exited"}')
def then_a(name,a,b):
    """B is restarted, then A too. After that A alone, twice"""
    A,B,A_,B_,ka,kb=pair(name,a,b); last=asked(A)[-1]; B=restart_b(name,b,B,kb,2); t=time.time(); r=recover(A,last,t,60)
    row(name,'B restarted, 60 s later',f'answered after {r} s' if r is not None else 'no answer yet')
    for n,what in ((2,'then A restarted as well'),(3,'A restarted again, B untouched'),(4,'A restarted again, B untouched')):
        stop(A); time.sleep(3); A=add(f'{name}-A{n}',a,[BIN/'new'/'node','probe',B_,'3000'],key=ka); assert wait(A,300); t=time.time(); r=recover(A,0,t,240); row(name,what,f'first answer after {r} s'); time.sleep(30)
def b_first(name,a,b):
    """B is restarted and is the first to send something, three times"""
    A,B,A_,B_,ka,kb=pair(name,a,b)
    for n in (2,3,4):
        last=asked(A)[-1]; B=restart_b(name,b,B,kb,n,peer=A_); t=time.time(); r=recover(A,last,t,240); row(name,f'B restarted and sends to A first ({n-1})',f"A's questions are answered again after {r} s, B's own first answer {'yes' if answers(B) else 'no'}"); time.sleep(40)
def issue_both(name,a,b):
    """main.cpp and main2.cpp: B is restarted, then A"""
    ka,kb=f'/tmp/{name}-a.key',f'/tmp/{name}-b.key'; newkey(a,ka); B_=newkey(b,kb); ok=0
    for n in range(1,7):
        B=add(f'{name}-B{n}',b,[BIN/'new'/'main2'],key=kb); assert wait(B,300,'session_create() took'); time.sleep(10)
        A=add(f'{name}-A{n}',a,[BIN/'new'/'main'],key=ka,env={'PEER_B':B_}); assert wait(A,300,'My I2P address'); t=time.time(); got=wait(B,60,'Hello from A to B!'); ok+=got
        row(name,f'main2.cpp started, then main.cpp ({n})',f'message received after {round(time.time()-t)} s' if got else 'message not received'); stop(A); stop(B); time.sleep(3)
    row(name,'total',f'{ok} of 6 received')
def issue_a_first(name,a,b):
    """B ran until a moment ago. main.cpp is started before main2.cpp"""
    ka,kb=f'/tmp/{name}-a.key',f'/tmp/{name}-b.key'; newkey(a,ka); B_=newkey(b,kb)
    B=add(f'{name}-B0',b,[BIN/'new'/'main2'],key=kb); assert wait(B,300,'session_create() took'); time.sleep(30)
    for n in (1,2,3):
        stop(B); time.sleep(5); A=add(f'{name}-A{n}',a,[BIN/'new'/'main'],key=ka,env={'PEER_B':B_}); assert wait(A,300,'My I2P address'); time.sleep(20)
        retry='trying again' in A.text(); B=add(f'{name}-B{n}',b,[BIN/'new'/'main2'],key=kb); assert wait(B,300,'session_create() took'); got=wait(B,90,'Hello from A to B!')
        row(name,f'main.cpp 20 s before main2.cpp, B stopped seconds earlier ({n})',f'A had to look again: {retry}, message received: {got}')
        stop(A); time.sleep(3); A=add(f'{name}-A{n}b',a,[BIN/'new'/'main'],key=ka,env={'PEER_B':B_}); got=wait(B,90,'Hello from A to B!'); row(name,f'  main.cpp started again ({n})',f'message received: {got}'); stop(A)
SETS={'java':[(only_b,'base1',0,1),(only_b,'base2',2,3),(then_a,'then-a',4,5)],
      'java-first':[(b_first,'b-first',0,1),(only_b,'main-branch',2,3,'main','main',{},230),(only_b,'lookup-every-time',4,5,'relookup','new')],
      'java-issue':[(issue_both,'issue-b-then-a',0,1),(issue_a_first,'issue-a-first',2,3),(only_b,'proper-close',4,5,'new','new',{'CLOSE':'1'})],
      'i2pd':[(only_b,'i2pd-i2pd',10,11),(only_b,'java-to-i2pd-2.56',0,12),(only_b,'i2pd-to-java',10,1),(then_a,'i2pd-then-a',11,10)],
      'i2pd-old':[(only_b,'java-to-i2pd-2.56',0,12),(then_a,'java-to-i2pd-2.56-then-a',1,12),(issue_both,'issue-i2pd-3.0.0',10,11)],
      'i2pd-wait':[(then_a,'2.56-wait-3',0,12),(then_a,'2.56-wait-10',1,12),(then_a,'2.56-wait-10-again',2,12)],
      'java-old':[(only_b,'base1',0,1),(then_a,'then-a',2,3),(b_first,'b-first',4,5)]}
GAP.update({'2.56-wait-10':10,'2.56-wait-10-again':10})
def guard(f,name,*a):
    try: f(name,*a)
    except Exception as e: traceback.print_exc(); bad.append(f'{name}: {e!r}')
def main():
    up(); say('waiting 120 s for exploratory tunnels'); time.sleep(120)
    ts=[threading.Thread(target=guard,args=s,daemon=True) for s in SETS[os.environ['SET']]]
    for t in ts: t.start(); time.sleep(1)
    end=time.time()+1020
    for t in ts: t.join(max(1,end-time.time()))
    for t,s in zip(ts,SETS[os.environ['SET']]):
        if t.is_alive(): bad.append(s[1]+': not finished in time')
    for c in list(cs.values()):
        if c.p.poll() is None: c.p.terminate()
    time.sleep(3)
    for c in list(cs.values()):
        s=hide(c.text()); c.log.write_text(s); (c.d/'i2p.key').unlink(missing_ok=True); print(f'\n==== {c.name} (r{c.i})'); print('\n'.join(l for l in s.splitlines() if re.search('RESULT|again|closed|Hello from|My I2P|took|SESSION STATUS',l))[-2500:])
    for i in J:
        ls=[re.sub(r'[A-Za-z0-9~-]{60,}={0,2}','...',l) for p in sorted((ROOT/f'r{i}'/'logs').glob('log-router-*.txt')) for l in p.read_text(errors='replace').splitlines()
            if 'OutboundClientMessageOneShot' in l or 'MessageOneShotJob' in l or re.search('leaseSet found locally|firing search|Send failed|lease for',l)]
        ls=[l for l in ls if re.search('leaseSet found locally|firing search|sending off leaseSet|Send failed|Added to cache|Expired from cache',l)]
        (OUT/f'r{i}-leasesets.txt').write_text('\n'.join(ls)); k=[re.search('leaseSet found locally|firing search|sending off leaseSet|Send failed|Added to cache|Expired from cache',l).group(0) for l in ls]
        if i%2==0: print(f'\n==== router r{i}: ',{x:k.count(x) for x in sorted(set(k))}); print('\n'.join(l[:260] for l,x in zip(ls,k) if x in ('firing search','sending off leaseSet'))[-3000:])
    for i in I2PD:
        f=ROOT/f'r{i}'/'i2pd.log'; ls=[l for l in f.read_text(errors='replace').splitlines() if re.search('Destination: |LeaseSet',l)] if f.exists() else []; (OUT/f'r{i}-destination.txt').write_text(hide('\n'.join(ls)))
        print(f'\n==== i2pd r{i}'); print(hide('\n'.join(ls))[-2500:])
    print('\n==== summary',os.environ['SET'],IMAGE.split('@')[0]); print('\n'.join(sorted(rows,key=lambda r:r.split(' | ')[0]))); print('\n'.join('INCOMPLETE '+b for b in bad)); sys.stdout.flush(); os._exit(1 if bad else 0)
main()
