"""Is an onion service reachable? Opens a SOCKS connection through our own Tor and closes it again, sends no data.
usage: probe.py ONION PORT SECONDS   exit 0 as soon as one connection worked"""
import socket,sys,time
host,port,end=sys.argv[1].encode(),int(sys.argv[2]),time.time()+int(sys.argv[3]); T0=time.time(); last=None
# 0xF0.. are Tor's ExtendedErrors
REP={0:'connected',1:'general failure',4:'host unreachable',5:'refused by the service',6:'timed out',0xF0:'descriptor not found: not published',0xF1:'descriptor invalid',0xF2:'introduction failed',0xF3:'rendezvous failed',0xF6:'bad address',0xF7:'introduction timed out'}
while True:
    try:
        s=socket.create_connection(('127.0.0.1',9060),10); s.settimeout(150); s.sendall(b'\5\1\0'); assert s.recv(2)==b'\5\0'
        s.sendall(b'\5\1\0\3'+bytes([len(host)])+host+port.to_bytes(2,'big')); r=s.recv(10); r=REP.get(r[1],hex(r[1])) if len(r)>1 else 'closed'; s.close()
    except Exception as e: r=repr(e)
    if r!=last: print(f'probe {host.decode()[:8]}... +{time.time()-T0:.0f}s: {r}',flush=True); last=r
    if r=='connected': sys.exit(0)
    if time.time()>end: sys.exit(1)
    time.sleep(10)
