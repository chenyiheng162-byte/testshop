#!/usr/bin/env python3
"""LAB ONLY: stands in for neroshopd. One client, one request after another, like ipc_server(). The delays are made up:
0.3 s for a listing of a seller who is online, 10 s for one who is offline (two timeouts of 5 s), then "Key not found"."""
import socket,sys,time,json,os,hashlib; sys.path.insert(0,'/tmp/pb'); import message_pb2 as pb
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(('127.0.0.1',50880)); s.listen(1); c,_=s.accept()
db=json.load(open('/tmp/listings.json')); log=open('/tmp/fake.log','a',buffering=1); t0=time.time()
while True:
    b=c.recv(4096)
    if not b: break
    m=pb.DhtMessage(); m.ParseFromString(b); q=m.query; key=q.args['key']; r=pb.DhtMessage(); r.response.version=q.version; r.response.tid=q.tid
    log.write(f'{time.time()-t0:.2f} {q.query} {db.get(key,{}).get("name",key[:12])}\n')
    if q.query=='get' and key=='status':
        for k,v in {'connected_peers':'3','active_peers':'3','idle_peers':'0','network_type':'tor','host':'x','port':'1'}.items(): r.response.response.data[k]=v
    elif q.query=='get' and key in db and not db[key]['offline']: time.sleep(.3); r.response.response.data['value']=db[key]['value']
    elif q.query=='get': time.sleep(10); r.error.code=11; r.error.message='Retrieve failed'; r.error.data=q.tid
    c.sendall(r.SerializeToString())
