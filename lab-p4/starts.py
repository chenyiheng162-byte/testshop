"""usage: LABPORT=P starts.py LABD OUT SOCKS N  - starts one node N times and checks that it stays up"""
from net import *
import socket
exe,out,S,N=os.path.abspath(sys.argv[1]),os.path.abspath(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4])
async def main():
    n=Net(setup=0,delay=0); await n.start(S); bad=0; why=''
    for i in range(N):
        d=D(exe,'x',onion('a'),out,S); await asyncio.sleep(.35)
        if d.p.poll() is not None or 'Failed to bind' in d.text(): bad+=1; why=(re.findall(r'.*Failed to bind.*',d.text()) or [d.p.poll()])[0]
        if d.p.poll() is None: d.p.kill(); d.p.wait()
    say(f'RESULT {N} starts, {bad} failed',why)
asyncio.run(main())
