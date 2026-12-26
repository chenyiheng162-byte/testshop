"""What the GUI does: one connection to the daemon's IPC port, protobuf messages (proto/message.proto) in and out.
Closing the connection stops the daemon, so it stays open. stdin: JSON lines {"q":"put|get","key":..,"value":..}"""
import json,socket,sys,time
def vi(n):
    o=b''
    while n>127: o+=bytes([n&127|128]); n>>=7
    return o+bytes([n])
def fld(n,b): return vi(n<<3|2)+vi(len(b))+b
def parse(b):
    i,o=0,{}
    def rd():
        nonlocal i; s=r=0
        while 1:
            c=b[i]; i+=1; r|=(c&127)<<s; s+=7
            if c<128: return r
    while i<len(b):
        t=rd()
        if t&7==0: v=rd()
        else: n=rd(); v=b[i:i+n]; i+=n
        o.setdefault(t>>3,[]).append(v)
    return o
for _ in range(600):
    try: s=socket.create_connection(('127.0.0.1',50880),5); break
    except OSError: time.sleep(.5)
else: sys.exit('no IPC')
s.settimeout(240); print(json.dumps({'ready':1}),flush=True)
for line in sys.stdin:
    r=json.loads(line); q=fld(1,b'1.0')+fld(2,r['q'].encode())
    for k in ('key','value'):
        if k in r: q+=fld(3,fld(1,k.encode())+fld(2,r[k].encode()))
    m=fld(1,q); assert len(m)<4096; t=time.time(); s.sendall(m); a=s.recv(65536); o=parse(a); res={'s':round(time.time()-t,2)}
    if 3 in o: e=parse(o[3][0]); res['error']=[e.get(1,[0])[0],e.get(2,[b''])[0].decode()]
    if 2 in o:
        for x in parse(parse(o[2][0]).get(2,[b''])[0]).get(1,[]): y=parse(x); res[y[1][0].decode()]=y.get(2,[b''])[0].decode()
        if r['q']=='get_providers': res['nodes']=[parse(x)[1][0].decode() for x in parse(parse(o[2][0]).get(2,[b''])[0]).get(2,[])]
    print(json.dumps(res),flush=True)
