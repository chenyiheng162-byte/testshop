"""按 i2p.i2p bcef560 的 SAMv3Handler.handle() 控制口循环写的模拟（不是真 Java I2P）：
READ_TIMEOUT=3 分钟无输入 → 发 PING；再 3 分钟没有 PONG → SESSION STATUS I2P_ERROR "PONG timeout" 并关闭。
UDP 转发带 FROM_PORT/TO_PORT，会话之间直接本机转发。用法 java_sim.py [READ_TIMEOUT 秒]"""
import socket,threading,time,sys,os,base64,hashlib
RT=float(sys.argv[1]) if len(sys.argv)>1 else 180
S={}; udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); udp.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,1<<17); udp.bind(('127.0.0.1',7655))
t0=time.time()
def log(*a): print(f'{time.time()-t0:7.1f}',*a,flush=True)
enc=lambda b:base64.b64encode(b).decode().replace('+','-').replace('/','~')
dec=lambda s:base64.b64decode(s.replace('-','+').replace('~','/'))
def b32(d): return base64.b32encode(hashlib.sha256(dec(d)).digest()).decode().lower().rstrip('=')+'.b32.i2p'
def handle(c):
    nick=None; last=0; buf=b''; c.settimeout(RT); c.sendall(b'')
    def w(s): c.sendall((s+'\n').encode())
    try:
        while True:
            try:
                while b'\n' not in buf:
                    d=c.recv(4096)
                    if not d: return
                    buf+=d
            except socket.timeout:
                now=time.time()
                if last:
                    if now-last>=RT-0.01: log(nick,'PONG timeout -> close'); w('SESSION STATUS RESULT=I2P_ERROR MESSAGE="PONG timeout"'); return
                else: last=now; log(nick,'-> PING'); w(f'PING {int(now*1000)}')
                continue
            line,buf=buf.split(b'\n',1); line=line.decode()
            if line.startswith('HELLO'): w('HELLO REPLY RESULT=OK VERSION=3.3')
            elif line.startswith('DEST GENERATE'):
                pub=os.urandom(384)+bytes([5,0,4,0,7,0,4]); w(f'DEST REPLY PUB={enc(pub)} PRIV={enc(pub+os.urandom(288))}')
            elif line.startswith('SESSION CREATE'):
                f=dict(x.split('=',1) for x in line.split()[2:]); nick=f['ID']; S[nick]=(enc(dec(f['DESTINATION'])[:391]),int(f['PORT'])); w(f"SESSION STATUS RESULT=OK DESTINATION={f['DESTINATION']}"); log(nick,'session created')
            elif line.startswith('PONG'):
                log(nick,'<-',line, 'ok' if last and line[5:]==str(int(last*1000)) else 'UNEXPECTED'); last=0
            elif line.startswith('NAMING LOOKUP'):
                n=line.split('NAME=')[1]; r=[d for d,_ in S.values() if b32(d)==n]; w(f'NAMING REPLY RESULT=OK NAME={n} VALUE={r[0]}' if r else f'NAMING REPLY RESULT=KEY_NOT_FOUND NAME={n}')
            else: log('?',line[:80])
    except OSError as e: log(nick,e)
    finally:
        S.pop(nick,None); c.close(); log(nick,'closed')
def u():
    while True:
        d=udp.recv(65536); h,p=d.split(b'\n',1); _,nick,dest=h.decode().split()[:3]
        if nick not in S: log('datagram dropped, no session for',nick); continue
        for full,port in list(S.values()):
            if dest in (full,b32(full)): udp.sendto(S[nick][0].encode()+b' FROM_PORT=0 TO_PORT=0\n'+p,('127.0.0.1',port))
threading.Thread(target=u,daemon=True).start()
l=socket.socket(); l.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); l.bind(('127.0.0.1',7656)); l.listen(8)
while True: threading.Thread(target=handle,args=(l.accept()[0],),daemon=True).start()
