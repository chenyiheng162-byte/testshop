# stand-in for neroshopd on 127.0.0.1:50880: answers "get" from memory, joins no network. The table command is copied from src/daemon/main.cpp
import sys,re,json,sqlite3,socket,hashlib,threading
sys.path.insert(0,sys.argv[2]); import message_pb2 as pb
src=open('src/daemon/main.cpp').read(); cmd=re.search(r'"(CREATE VIRTUAL TABLE mappings.*?;)"',src).group(1).replace('\\"','"')
db=sqlite3.connect(sys.argv[1]); db.execute(cmd); store={}
L=[("Red Running Shoes",["footwear"]),("Blue Shoes",[]),("Wireless Mouse",[]),("iPhone 15 Pro Case",["phone"]),("Joyner's album",[]),("T-Shirt black",[]),("初音未来 手办",[]),("urn:isbn:12345 book",[]),("SKU_99 lamp",[]),("AB-12-CD cable",[]),("rock'n'roll poster",[])]
for i,(n,t) in enumerate(L):
    k=hashlib.sha3_256(n.encode()).hexdigest()
    v=dict(metadata="listing",id=f"id-{i}",seller_id="5"*95,quantity=1,price=1.0,currency="USD",condition="New",date="2026-12-25",location="Germany",product=dict(id=f"p-{i}",name=n,description="",category="Miscellaneous",tags=t))
    store[k]=json.dumps(v)
    for r in [n,"Miscellaneous",*t,"Germany",f"id-{i}",f"p-{i}","5"*95]: db.execute("INSERT INTO mappings VALUES(?,?,'listing')",(r,k))
db.commit(); db.close()
def serve(c):
    while (d:=c.recv(65536)):
        q=pb.DhtMessage(); q.ParseFromString(d); r=pb.DhtMessage(); r.response.version="x"
        r.response.response.data["value"]=store[q.query.args["key"]]; c.sendall(r.SerializeToString())
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(("127.0.0.1",50880)); s.listen(); print("stand-in ready",flush=True)
while 1: threading.Thread(target=serve,args=(s.accept()[0],),daemon=True).start()
