"""Simulated Tor for the lab: a SOCKS5 proxy that maps .onion names to local ports.
Not Tor: only the parts that matter here (setup delay, latency, a hidden service that is not reachable yet)."""
import asyncio, time, os, sys, signal, pathlib, shutil, subprocess, re
PORT=int(os.environ.get('LABPORT','53981'))
SEED='k33yv63yezwur5n2mbuqrb64iwdovnpw7lsuuursu35hvvj24myx2ryd.onion'
def onion(c): return c*56+'.onion'
T0=time.time()
def say(*a): print(f'{time.time()-T0:6.1f}s',*a,flush=True)
class Net:
    def __init__(s,setup=1.5,delay=0.25): s.setup,s.delay,s.up,s.conns,s.count=setup,delay,{},[],{}; s.reset=set(); s.where={}; s.wrong=0
    async def start(s,port): s.srv=await asyncio.start_server(s.on,'127.0.0.1',port)
    async def on(s,r,w):
        try:
            await r.readexactly(3); w.write(b'\5\0')
            h=await r.readexactly(5); host=(await r.readexactly(h[4])).decode(); port=int.from_bytes(await r.readexactly(2),'big')
            s.count[host[:4]]=s.count.get(host[:4],0)+1
            await asyncio.sleep(s.setup); t=s.up.get(host)
            if t is None or time.time()<t: w.write(b'\5\4\0\1'+bytes(6)); await w.drain(); w.close(); return
            if host in s.reset: w.write(b'\5\0\0\1'+bytes(6)); await w.drain(); w.close(); return  # circuit dies right after it was built
            m=s.where[host]() if host in s.where else port   # every node on a computer of its own: the address decides, not the port
            if m!=port: s.wrong+=1
            r2,w2=await asyncio.open_connection('127.0.0.1',m or port)
            w.write(b'\5\0\0\1'+bytes(6)); s.conns.append((host,w,w2))
            await asyncio.gather(s.pipe(r,w2),s.pipe(r2,w))
        except (OSError,asyncio.IncompleteReadError):
            w.close()
    async def pipe(s,r,w):
        async def later(b):
            await asyncio.sleep(s.delay)
            try:
                if b: w.write(b)
                else: w.close()
            except OSError: pass
        ts=[]
        while True:
            try: b=await r.read(65536)
            except OSError: b=b''
            ts.append(asyncio.create_task(later(b)))
            if not b: break
        await asyncio.gather(*ts)
class D:
    def __init__(s,exe,name,addr,root,socks,env={},keep=False):
        s.name,s.addr=name,addr; s.d=pathlib.Path(root)/name; keep or shutil.rmtree(s.d,ignore_errors=True)
        h=s.d/'~/Library/Preferences/neroshop/tor/hidden_service_1'; h.mkdir(parents=True,exist_ok=True); (h/'hostname').write_text(addr+'\n')
        if addr==SEED: s.port_free()
        s.log=open(s.d/'out.txt','ab'); s.t=time.time()
        s.p=subprocess.Popen([exe,str(socks)],cwd=s.d,stdout=s.log,stderr=subprocess.STDOUT,env=dict(os.environ,**env))
    def port_free(s):
        import socket
        for _ in range(300):
            k=socket.socket()
            try: k.bind(('',PORT)); return
            except OSError: time.sleep(.2)
            finally: k.close()
        raise SystemExit('seed port is busy')
    def text(s): return (s.d/'out.txt').read_text(errors='replace')
    def peers(s): m=re.findall(r'LAB peers (\d+)',s.text()); return int(m[-1]) if m else 0
    def state(s):
        rc=s.p.poll(); t=s.text()
        return f"{s.name}: peers={s.peers()} timeouts={t.count('send_ping: Timeout')} double_close={t.count('LAB double close')} {'running' if rc is None else 'EXIT '+(signal.Signals(-rc).name if rc<0 else str(rc))}"
    def stop(s):
        if s.p.poll() is None:
            s.p.send_signal(signal.SIGINT)
            try: s.p.wait(90)
            except subprocess.TimeoutExpired: s.p.kill(); s.p.wait(); return 'killed'
        return 'stopped'
