"""neroshopd on the real Tor network, every daemon in its own container with its own Tor.
1. public: a fresh daemon, unmodified binary: does the project's own seed node answer?
2. our own seed (the compiled-in seed address is replaced in a copy of the binary), then nodes a and b, both fresh: do they find each other?
3. node c, started later, while a and b are already reachable: does it find a?
usage: lab.py NEROSHOPD OUT_DIR"""
import subprocess as sp, pathlib, sys, time, re, os
exe,out=pathlib.Path(sys.argv[1]).resolve(),pathlib.Path(sys.argv[2]).resolve(); out.mkdir(parents=True,exist_ok=True)
SEED=b'k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'; T0=time.time()
say=lambda *a: print(f'{time.time()-T0:6.0f}s',*a,flush=True)
run=lambda *c: sp.run([str(x) for x in c],capture_output=True,text=True)
clean=lambda s: re.sub(r'\x1b\[[0-9;]*m','',s)
os.chmod(exe,0o755)
sp.run(['docker','build','-t','lab',str(pathlib.Path(__file__).parent)],check=True)
def start(name,binary):
    os.chmod(binary,0o755)
    r=run('docker','run','-d','--init','--user','n','--name',name,'-v',f'home-{name}:/home/n','-v',f'{binary}:/neroshopd:ro','lab','stdbuf','-oL','/neroshopd','--network','tor'); assert r.returncode==0,r.stderr
    say('start',name); return name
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
def main():
    r=run('docker','run','--rm','-v',f'{exe}:/neroshopd:ro','lab','ldd','/neroshopd').stdout; assert 'not found' not in r,r
    p=start('public',exe); got=wait(lambda:f'RECEIVED from {SEED.decode()}' in log(p),600)
    say('RESULT public seed node answered a fresh node:',got); 
    print('\n'.join(l for l in log(p).splitlines() if re.search(r'RECEIVED|SENT|join|Timeout|SOCKS5|Bootstrapped (0|50|100)',l))[-5000:],flush=True)
    s=start('seed',exe); assert wait(lambda:onion(s),120),log(s)[-3000:]
    addr=onion(s); raw=exe.read_bytes(); assert raw.count(SEED)>=1
    lab=out.parent/'neroshopd-lab'; lab.write_bytes(raw.replace(SEED,addr.encode())); os.chmod(lab,0o755)
    run('docker','stop','-t','20',s); run('docker','rm',s); start(s,lab); say('seed of this test:',addr)  # same home volume, so same onion
    assert wait(lambda:'Listening on 127.0.0.1:50881' in log(s),120),log(s)[-3000:]
    time.sleep(120); a=start('a',lab); time.sleep(5); b=start('b',lab); t=time.time()
    ok=wait(lambda:onion(a) and onion(b) and (added(b,onion(a)) or added(a,onion(b))),900)
    say('RESULT fresh nodes a and b found each other:',ok,f'after {time.time()-t:.0f}s')
    c=start('c',lab); t=time.time(); ok=wait(lambda:added(c,onion(a)),600)
    say('RESULT later node c found node a:',ok,f'after {time.time()-t:.0f}s')
    for n in (p,s,a,b,c): say(n,'container:',alive(n),'| ping timeouts:',log(n).count('send_ping: Timeout'))
try: main()
finally:
    for n in ('public','seed','a','b','c'):
        t=log(n)
        if t: (out/f'{n}.txt').write_text(t)
        run('docker','rm','-f',n); run('docker','volume','rm',f'home-{n}')
