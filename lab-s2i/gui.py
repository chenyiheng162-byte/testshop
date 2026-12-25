"""usage: gui.py OUT SCENARIO RUN_DIR SOCKS_PORT   real node.cpp daemons on 127.0.0.1, simulated Tor (net.py), guisim = the loop of Backend::getListings()
blip:     buyer and seller online, the seller's onion is unreachable for a while, the buyer looks at the listings, the seller is back
restart:  the buyer's daemon and GUI are restarted, the GUI asks for the listings at once
two:      seller s goes offline, seller t stays online"""
import asyncio,sys,os,time,re,subprocess; from net import *
out,which,root,SOCKS=os.path.abspath(sys.argv[1]),sys.argv[2],os.path.abspath(sys.argv[3]),int(sys.argv[4]); exe=out+'/labd'
def listings(d): m=re.findall(r'LAB listings (\d+)',d.text()); return int(m[-1]) if m else 0
async def until(f,sec):
    e=time.time()+sec
    while time.time()<e:
        if f(): return True
        await asyncio.sleep(.2)
    return False
class Gui:
    def __init__(s,d):
        s.f=open(d.d/'gui.txt','a+'); s.k=s.f.tell(); s.path=d.d/'gui.txt'; s.p=subprocess.Popen([out+'/guisim'],cwd=d.d,stdin=subprocess.PIPE,stdout=s.f,stderr=open(d.d/'gui.err','a'))
    async def ask(s,label,sec=200):
        k=len(s.path.read_text()); s.p.stdin.write((label+'\n').encode()); s.p.stdin.flush()
        ok=await until(lambda:'\n' in s.path.read_text()[k:],sec); say(s.path.read_text()[k:].strip() if ok else f'GUI {label}: no answer in {sec} s, exit={s.p.poll()}')
    def close(s): s.p.stdin.close(); s.p.wait(10)
async def main():
    n=Net(); await n.start(SOCKS); ds=[]; loop=asyncio.get_event_loop()
    def up(name,addr,env={},keep=False): n.up[addr]=time.time(); d=D(exe,name,addr,root,SOCKS,env,keep); ds.append(d); return d
    def cut(a):
        n.up.pop(a,None)
        for h,w,w2 in n.conns:
            if h==a: w.close(); w2.close()
        n.conns=[c for c in n.conns if c[0]!=a]
    if which=='delist':
        s=up('seed',SEED); await asyncio.sleep(2); s=up('seller',onion('s'),{'LAB_IPC':'1','LAB_LISTING':'item-1'}); await until(lambda:'join returned' in s.text(),60); g=Gui(s); await g.ask('own listing'); await g.ask('delist item-1'); await g.ask('after'); g.p.stdin.close()
        for d in ds: await loop.run_in_executor(None,d.stop)
        return
    up('seed',SEED); await asyncio.sleep(2); S,T,B=onion('s'),onion('t'),onion('b'); IPC={'LAB_IPC':'1'}
    try:
        b=up('buyer',B,IPC); await until(lambda:'join returned' in b.text(),60)
        # sellers join, then a second buyer-side ping is needed on main: start them first instead
        for d in [b]: await loop.run_in_executor(None,d.stop)
        ds.remove(b); s=up('seller',S,{'LAB_LISTING':'item-1'}); await until(lambda:'join returned' in s.text(),60); want=1
        if which in('two','lost'): t=up('seller2',T,{'LAB_LISTING':'item-2'}); await until(lambda:'join returned' in t.text(),60); want=2
        b=up('buyer',B,IPC); ok=await until(lambda:listings(b)>=want and 'join returned' in b.text(),90); say('buyer has',listings(b),'peers',b.peers()); g=Gui(b); await g.ask('all online')
        if which in('blip','two'):
            cut(S); say('--- seller unreachable'); await g.ask('seller away 1'); await g.ask('seller away 2')
            if which=='two': [await g.ask(f'seller away {i}') for i in (3,4)]
            n.up[S]=time.time(); say('--- seller back')
            for i in range(int(os.environ.get('ROUNDS','7'))): await asyncio.sleep(0 if i==0 else 60); await g.ask(f'back +{i} min')
        if which=='restart':
            g.close(); await until(lambda:b.p.poll() is not None,30); say('--- buyer daemon and GUI closed',b.stop()); k=len(b.text()); b=up('buyer',B,IPC,True)
            await until(lambda:'LAB up' in b.text()[k:],20); await asyncio.sleep(float(os.environ.get('WAIT','0.3'))); g=Gui(b); await g.ask('right after start')
            await until(lambda:'join returned' in b.text()[k:],60); say('buyer peers',b.peers())
            for i in range(int(os.environ.get('ROUNDS','7'))): await asyncio.sleep(0 if i==0 else 60); await g.ask(f'restarted +{i} min')
        if which=='lost':
            cut(S); say('--- seller 1 gone for good')
            for i in range(20): await g.ask(f'gone {i}'); await asyncio.sleep(4)
        for d in ds: say(d.state())
        g.p.stdin.close()
    finally:
        for d in ds: await loop.run_in_executor(None,d.stop)
asyncio.run(main())
