"""What the person testing #330 sees when something is done in an unusual order. Real routers, private Docker network
(own network id, --internal, no reseed; set up by lab-mixed/lab.py). BIN_DIR has old/ and new/{main,main2,peer}.
Usage: sudo python3 lab-payer/lab.py JAVA_IMAGE BIN_DIR OUT_DIR 0"""
import pathlib,sys,signal
src=(pathlib.Path(__file__).resolve().parent.parent/'lab-mixed'/'lab.py').read_text()
assert src.rstrip().endswith('\nmain()')
base=pathlib.Path(__file__).resolve().parent.parent
__file__=str(base/'lab-mixed'/'lab.py'); exec(compile(src.rstrip()[:-len('main()')],'lab-mixed/lab.py','exec'))
hide=lambda s: re.sub(r'[A-Za-z0-9~-]{400,}={0,2}',lambda m:m.group(0)[:12]+'...',s)
cs={}; bad=[]
def add(name,i,cmd,**k): cs[name]=Client(name,i,cmd,**k); return cs[name]
def wait(c,sec,what='SESSION STATUS RESULT=OK'):
    end=time.time()+sec
    while time.time()<end and what not in c.text() and c.p.poll() is None: time.sleep(.5)
    time.sleep(.5); return what in c.text()
addr=lambda c: re.search(r'RESULT ready (\S+)',c.text()).group(1)
def result(ok,must,*a):
    say('PASS' if ok else ('FAIL' if must else 'INFO not ok'),*a)
    if must and not ok: bad.append(' '.join(map(str,a)))
def stop(c,sig=signal.SIGINT):
    c.p.send_signal(sig); c.p.wait(20)
def keep(c,path): shutil.copy(c.d/'i2p.key',path); return path
def main():
    up(); say('waiting 150 s for exploratory tunnels'); time.sleep(150)
    r=sp.run([BIN/'new'/'main2'],cwd=OUT,capture_output=True,text=True); say('SAM bridge not started: exit',r.returncode); print(r.stderr)
    result('configclients' in r.stderr,True,'the error for a missing SAM bridge explains itself')
    echo=add('echo',5,[BIN/'new'/'peer']); result(wait(echo,330,'RESULT ready'),True,'echo peer is ready'); time.sleep(20); E=addr(echo)
    # stop and start again at once, same key, same session ID ("uno"), four times
    for v,i in (('old',0),('new',1)):
        key=f'/tmp/quick-{v}.key'; newkey(i,key); ok=0
        for n in range(4):
            c=add(f'quick-{v}-{n}',i,[BIN/v/'main'],env={'PEER_B':E},key=key); up_=wait(c,240); dup='DUPLICATED' in c.text() or 'still has a session' in c.text()
            got=up_ and wait(c,60,'My I2P address'); time.sleep(12); alive=c.p.poll() is None; ok+=bool(got and alive)
            say(f'quick restart, {v} client, start {n}: session {up_}, router answered DUPLICATED {dup}, still running {alive}')
            if alive: stop(c)
        result(ok==4,v=='new',f'quick restart, {v} client: {ok} of 4 starts worked')
        time.sleep(5)
    time.sleep(20); n=echo.text().count('RESULT echo 18 bytes'); result(n>=4,False,f'echo peer received {n} messages from main.cpp (single datagrams, some may be lost)')
    # both programs with one router, B first
    k2='/tmp/same2.key'; b=newkey(2,k2); B=add('same-router-B',2,[BIN/'new'/'main2'],key=k2); wait(B,240); time.sleep(5)
    A=add('same-router-A',2,[BIN/'new'/'main'],env={'PEER_B':b}); wait(A,240,'My I2P address')
    result(wait(B,90,'Hello from A to B!'),True,'A and B on one router: message received')
    # forgot to change SAM_DEFAULT_PRIVKEY_PATH: both use one key
    D=add('same-key',2,[BIN/'new'/'main'],env={'PEER_B':b},key=k2); t=time.time()
    while D.p.poll() is None and time.time()-t<60: time.sleep(1)
    result(D.p.poll()==1 and 'Another program' in D.text(),True,f'same key twice: exit {D.p.poll()} after {time.time()-t:.0f} s, explained'); result(B.p.poll() is None,True,'the first program is not affected')
    # keys created by the other kind of router
    for name,frm,to in (('i2pd 3.0.0 key on Java I2P',10,3),('i2pd 2.56.0 key on Java I2P',12,3),('Java I2P key on i2pd 3.0.0',3,11)):
        k=f'/tmp/cross{frm}.key'; a=newkey(frm,k); c=add(f'cross-{frm}-{to}',to,[BIN/'new'/'peer',E],key=k)
        t=time.time()
        while c.p.poll() is None and time.time()-t<480: time.sleep(1)
        ready=re.search(r'RESULT ready (\S+)',c.text()); result(c.p.poll()==0 and ready and ready.group(1)==a,True,f'{name}: exit {c.p.poll()}, same address kept {bool(ready and ready.group(1)==a)}')
    # B is closed and opened again while A keeps running
    e2=add('restart-echo-1',4,[BIN/'new'/'peer']); wait(e2,240,'RESULT ready'); time.sleep(20); k=keep(e2,'/tmp/restart.key'); E2=addr(e2)
    p=add('restart-A',0,[BIN/'new'/'peer',E2,'60']); wait(p,400,'RESULT round 1, 20002'); stop(e2); time.sleep(3)
    e3=add('restart-echo-2',4,[BIN/'new'/'peer'],key=k); wait(e3,240,'RESULT ready'); t=time.time()
    while p.p.poll() is None and time.time()-t<420: time.sleep(1)
    result(p.p.poll()==0,False,'B restarted while A keeps its session: round 2 about one minute later'); print('\n'.join(l for l in p.text().splitlines() if 'RESULT' in l))
    # address of B not changed in main.cpp
    # and the router is restarted while a client is running
    P=add('unchanged-address',0,[BIN/'new'/'main'],env={'PEER_B':'pbdcncqgmgnan67ej72o7obbuvpy3wd3vhyyh4xty2luxbgmmyaq.b32.i2p'})
    k=f'/tmp/rr.key'; newkey(4,k); stop(e3); time.sleep(5); rr=add('router-restart',4,[BIN/'new'/'main2'],key=k); wait(rr,240); time.sleep(3)
    run('docker','restart','-t','60','r4'); time.sleep(3); result('closed the SAM session' in rr.text() and rr.p.poll() is None,True,'router restarted: the client says that the session is gone')
    stop(rr)
    for _ in range(60):
        if run(*ns(4,'bash','-c','</dev/tcp/127.0.0.1/7656')).returncode==0: break
        time.sleep(3)
    r2=add('after-router-restart',4,[BIN/'new'/'main2'],key=k); result(wait(r2,400),True,'started again after the router restart: session is up')
    t=time.time()
    while P.p.poll() is None and time.time()-t<260: time.sleep(1)
    result('Could not resolve' in P.text() or 'Timed out' in P.text(),True,f'unchanged example address: exit {P.p.poll()}, the error names the address')
    result(echo.p.poll() is None,True,'echo peer kept its session throughout')
    for c in cs.values():
        if c.p.poll() is None: c.p.terminate()
    time.sleep(3)
    for c in cs.values():
        s=hide(c.text()); c.log.write_text(s); (c.d/'i2p.key').unlink(missing_ok=True); print(f'\n==== {c.name} (r{c.i}) output'); print(s[-1800:])
    (OUT/'i2p.key').unlink(missing_ok=True)
    print('\n==== summary'); print('\n'.join('FAIL '+b for b in bad) or 'all required checks passed'); sys.exit(1 if bad else 0)
main()
