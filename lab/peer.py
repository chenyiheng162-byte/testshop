"""One SAM datagram client, nothing of neroshop in it. Same SESSION CREATE line as SamClient.
argv: name keyfile mode peerfile   mode: hb (one send every 300 s, like Node::heartbeat()) | echo | probe (echo + send every 5 s) | once (echo + one send at the start) | idle5 (= echo, starts to probe when the file <keyfile>.go exists)
Prints JSON lines: ready, sent, got (first of every kind and all probes)."""
import json,os,select,socket,sys,time
PORT=int(os.environ.get('PEERPORT','50881')); name,kf,mode,pf=sys.argv[1:5]; t=lambda: round(time.time(),2)
def out(**k): print(json.dumps(dict(t=t(),**k)),flush=True)
def sam():
    s=socket.create_connection(('127.0.0.1',7656),10); s.settimeout(120); return s,s.makefile('rw',newline='\n')
def cmd(f,c): f.write(c+'\n'); f.flush(); return f.readline().strip()
for k in range(6):
    s,f=sam(); cmd(f,'HELLO VERSION MIN=3.1 MAX=3.3')
    if not os.path.exists(kf):
        r=dict(x.split('=',1) for x in cmd(f,'DEST GENERATE SIGNATURE_TYPE=7').split() if '=' in x); open(kf,'w').write(r['PRIV']); open(kf+'.pub','w').write(r['PUB'])
    u=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); u.bind(('127.0.0.1',PORT)); sid=f'{name}{os.getpid()}'
    r=cmd(f,f'SESSION CREATE STYLE=DATAGRAM ID={sid} DESTINATION={open(kf).read()} PORT={PORT} HOST=127.0.0.1 i2cp.leaseSetEncType=4,0')
    if 'RESULT=OK' in r: break
    out(ev='refused',r=r[:60]); u.close(); s.close(); time.sleep(3)
else: sys.exit('no session')
out(ev='ready'); n=0; nxt=time.time(); peer=None
def send(dst,txt): u.sendto(f'3.0 {sid} {dst}\n{txt}'.encode(),('127.0.0.1',7655))
while True:
    on=mode in('probe','hb') or (mode=='once' and n==0) or (mode=='idle5' and os.path.exists(kf+'.go'))
    if on and time.time()>=nxt and os.path.exists(pf):
        peer=peer or open(pf).read(); n+=1; nxt=time.time()+(300 if mode=='hb' else 5); send(peer,f'PING {name} {n}'); out(ev='sent',n=n)
    if select.select([u],[],[],.2)[0]:
        h,_,b=u.recvfrom(65536)[0].decode().partition('\n'); out(ev='got',m=b)
        if b.startswith('PING'): send(h.split()[0],'PONG'+b[4:]+' by '+name)
