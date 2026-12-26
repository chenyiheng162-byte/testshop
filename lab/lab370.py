"""usage: lab370.py LABD OUT_DIR SOCKS_PORT SCENARIO   (run inside its own network namespace). Simulated SOCKS proxy, not Tor."""
import asyncio,sys,os,time,re,pathlib,stat
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
os.environ['LABPORT']='41000'
from net import *
exe,out,SOCKS,which=os.path.abspath(sys.argv[1]),pathlib.Path(sys.argv[2]).resolve(),int(sys.argv[3]),sys.argv[4]
out.mkdir(parents=True,exist_ok=True)
class N(Net):
    pings=[]
    async def pipe(s,r,w):
        class Tap:
            async def read(_,n):
                b=await r.read(n)
                if len(b)>64 and b'\x04ping' in b and b'query' not in b[:4]: s.pings.append(b)
                return b
        await Net.pipe(s,Tap(),w)
async def until(f,sec):
    e=time.time()+sec
    while time.time()<e:
        if f(): return True
        await asyncio.sleep(.2)
    return False
async def main():
    n=N(); await n.start(SOCKS); ds=[]
    def up(name,addr,after=0,x=exe):
        n.up[addr]=time.time()+after; d=D(x,name,addr,out,SOCKS); ds.append(d); return d
    alive=lambda d: d.p.poll() is None
    try:
        if which=='late30':
            seed=up('seed',SEED); await asyncio.sleep(2); a=up('a',onion('a')); await until(lambda:a.peers()>=0 and 'join returned' in a.text(),30); await asyncio.sleep(3)
            t=time.time(); b=up('b',onion('b'),after=30); ok=await until(lambda:b.peers()>0,100); say(f'RESULT late30 found={ok} after={time.time()-t:.0f}s peers={b.peers()}')
        if which=='both40':
            seed=up('seed',SEED); await asyncio.sleep(2); t=time.time(); a=up('a',onion('a'),after=40); await asyncio.sleep(1.5); b=up('b',onion('b'),after=40)
            ok=await until(lambda:a.peers()>0 and b.peers()>0,130); say(f'RESULT both40 found={ok} after={time.time()-t:.0f}s peers={a.peers()},{b.peers()}')
        if which=='seedlate':
            import socket; hold=socket.socket(); hold.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); hold.bind(('',PORT)); hold.listen()
            a=up('a',onion('a')); await asyncio.sleep(1.5); b=up('b',onion('b')); await asyncio.sleep(25); hold.close(); t=time.time(); seed=up('seed',SEED)
            ok=await until(lambda:a.peers()>0 and b.peers()>0,120); say(f'RESULT seedlate found={ok} after={time.time()-t:.0f}s peers={a.peers()},{b.peers()}')
        if which=='sigpipe':
            seed=up('seed',SEED); await asyncio.sleep(2); a=up('a',onion('a')); await asyncio.sleep(1.5); b=up('b',onion('b'))
            await until(lambda:a.peers()>0 and b.peers()>0 and n.pings,60)
            port=int(re.findall(r'LAB up \S+:(\d+)',b.text())[-1]); q=onion('q')
            f=n.pings[0]; L=int.from_bytes(f[:4],'big'); f=f[:4]+b'q'*56+f[60:4+L]
            async def rude(r,w):
                try: await r.read(1)
                except OSError: pass
                w.transport.abort()
                for c in n.conns:
                    if c[0]==q: c[1].transport.abort()
            srv=await asyncio.start_server(rude,'127.0.0.1',0); fp=srv.sockets[0].getsockname()[1]
            n.up[q]=time.time(); n.where[q]=lambda: fp
            rounds=0
            for i in range(10):
                if not alive(b): break
                r,w=await asyncio.open_connection('127.0.0.1',port); 
                for k in range(20): w.write(f); await asyncio.sleep(.05)
                await w.drain(); w.close(); rounds+=1; await asyncio.sleep(5)
            say(f'RESULT sigpipe rounds={rounds} alive={alive(b)} exit={b.p.poll()}')
        if which=='cuts':
            w=out/'strace.sh'; w.write_text(f'#!/bin/sh\nexec strace -D -f -qq -Z -e trace=close -o close.txt {exe} "$@"\n'); w.chmod(0o755)
            seed=up('seed',SEED,x=str(w)); await asyncio.sleep(2); nodes=[]
            for c in 'abcde': nodes.append(up(c,onion(c),x=str(w))); await asyncio.sleep(1.5)
            for i in range(20):
                await asyncio.sleep(4)
                for c in n.conns:
                    for wr in c[1:]: wr.transport.abort()
                n.conns.clear()
            await asyncio.sleep(3); running=[alive(d) for d in ds]
            for d in ds: d.stop()
            bad={d.name:len(re.findall(r'close\(\d+\)\s+= -1 EBADF',(d.d/'close.txt').read_text(errors='replace'))) for d in ds}
            say(f'RESULT cuts double_close={sum(bad.values())} per_node={bad} running={running}')
    finally:
        for d in ds: say(d.name,'exit',d.p.poll(),await asyncio.get_event_loop().run_in_executor(None,d.stop),'peers',d.peers())
asyncio.run(main())
