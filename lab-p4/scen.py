"""usage: scen.py LABD SCENARIO OUT_DIR SOCKS_PORT [SECONDS] [OLD_LABD]
buyer/seller are plain nodes, the names only say who has a listing."""
import asyncio,sys,os,time,socket; from net import *
exe,which,out,SOCKS=os.path.abspath(sys.argv[1]),sys.argv[2],os.path.abspath(sys.argv[3]),int(sys.argv[4]); T=int(sys.argv[5]) if len(sys.argv)>5 else 60
old=os.path.abspath(sys.argv[6]) if len(sys.argv)>6 else exe
S={'LAB_LISTING':'item-1'}
def listings(d): m=re.findall(r'LAB listings (\d+)',d.text()); return int(m[-1]) if m else 0
async def until(f,sec):
    e=time.time()+sec
    while time.time()<e:
        if f(): return True
        await asyncio.sleep(.2)
    return False
async def main():
    n=Net(); await n.start(SOCKS); ds=[]
    def up(name,addr,env={},x=exe,keep=False): n.up[addr]=time.time(); d=D(x,name,addr,out,SOCKS,env,keep); ds.append(d); say('start',name,'(old build)' if x!=exe else ''); return d
    async def fetch(d):
        (d.d/'get').write_text(''); await until(lambda:'LAB get' in d.text(),40); say(' ',re.findall(r'LAB get .*',d.text()) or 'no answer')
    async def wait(d,want,label):
        t=time.time(); ok=await until(lambda:listings(d)>=want,T); say(f'RESULT {label}:','yes, after' if ok else 'NO, waited',f'{time.time()-t:.0f}s'); 
        if ok and want==1: await fetch(d)
    seed=up('seed',SEED); await asyncio.sleep(2)
    try:
        if which=='seller-first': s=up('seller',onion('s'),S); await until(lambda:'join returned' in s.text(),60); b=up('buyer',onion('b')); await wait(b,1,'buyer sees the listing')
        if which=='seller-second': b=up('buyer',onion('b'),x=old); await until(lambda:'join returned' in b.text(),60); s=up('seller',onion('s'),S); await until(lambda:s.peers()>0 and b.peers()>0,60); say('connected: buyer',b.peers(),'seller',s.peers()); await wait(b,1,'buyer sees the listing')
        if which=='new-listing': s=up('seller',onion('s'),S); await until(lambda:'join returned' in s.text(),60); b=up('buyer',onion('b'),x=old); await until(lambda:listings(b)>=1 and 'join returned' in b.text(),60); say('buyer has',listings(b)); (s.d/'new').write_text(''); await wait(b,2,'buyer sees the listing added later')
        if which in('restart-one','restart-both'):  # seed node gone, then nodes that already knew each other are restarted
            b=up('buyer',onion('b')); await until(lambda:'join returned' in b.text(),60); s=up('seller',onion('s')); await until(lambda:s.peers()>0 and b.peers()>0,60); say('connected: buyer',b.peers(),'seller',s.peers())
            stop=lambda d: asyncio.get_event_loop().run_in_executor(None,d.stop)
            await stop(seed); n.up.pop(SEED); hold=socket.socket(); hold.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); hold.bind(('127.0.0.1',PORT)); hold.listen(); await stop(b) # hold: on one computer the restarted node could take the seed's port 
            if which=='restart-both': await stop(s); s=up('seller',onion('s'),keep=True); await asyncio.sleep(1)
            k=len(b.text()); b=up('buyer',onion('b'),keep=True); t=time.time(); ok=await until(lambda:'LAB peers 1' in b.text()[k:],T); say('RESULT restarted node has a peer:','yes, after' if ok else 'NO, waited',f'{time.time()-t:.0f}s')
        if which=='many':  # 100 listings, then one more and one edited: only those two may be sent again
            N=100; msgs=lambda: b.text().count('test item ')+b.text().count('edited item ')
            b=up('buyer',onion('b')); await until(lambda:'join returned' in b.text(),60); s=up('seller',onion('s'),{'LAB_N':str(N)}); await until(lambda:s.peers()>0,60); t=time.time()
            ok=await until(lambda:listings(b)>=N,T); say(f'RESULT buyer has {listings(b)} listings:',ok,f'after {time.time()-t:.0f}s, map messages received: {msgs()}')
            (s.d/'new').write_text(''); (s.d/'edit').write_text(''); ok=await until(lambda:listings(b)>=N+1 and 'edited item' in b.text(),400); await asyncio.sleep(320)
            say('RESULT new and edited arrived:',ok,f'map messages received in total: {msgs()}')
        for d in ds: say(d.state(), re.findall(r'LAB (?:peers|listings|put).*',d.text()))
        say('RESULT seed port ok:', 'seed=1' in seed.text())
    finally:
        for d in ds: say(d.name,await asyncio.get_event_loop().run_in_executor(None,d.stop))
asyncio.run(main())
