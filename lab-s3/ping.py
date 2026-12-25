import socket,sys,time
# DhtMessage{query{version:"1.0" query:"ping" tid:"s3"}}
q=b'\x0a\x031.0\x12\x04ping\x22\x02s3'; m=b'\x0a'+bytes([len(q)])+q
s=socket.create_connection(('127.0.0.1',50880),5); s.settimeout(10); s.sendall(m); r=s.recv(4096); print('reply',len(r),'bytes',r); sys.exit(0 if b's3' in r else 1)
