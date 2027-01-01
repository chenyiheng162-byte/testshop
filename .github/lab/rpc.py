from lab import *
from collections import Counter
import http.client, http.server
clock=time.monotonic
def post(path,body=b'{}',typ='application/json'):
    c=http.client.HTTPConnection(NODEIP,28081,timeout=80)
    try:
        c.request('POST',path,body,{'Content-Type':typ})
        r=c.getresponse()
        return r.status,r.read(),r.getheader('Content-Type','application/json')
    finally: c.close()
def call(method,**args):
    status,data,_=post('/json_rpc',json.dumps(dict(jsonrpc='2.0',id='0',method=method,params=args)).encode())
    obj=json.loads(data)
    need(status==200 and 'result' in obj,'monerod '+method+' failed '+str(obj.get('error',{}).get('code','')))
    return obj['result']
def tip(): return json.loads(post('/get_height')[1])['height']
def mine(address,n):
    before=tip()
    while n:
        k=min(n,10)
        call('generateblocks',amount_of_blocks=k,wallet_address=address)
        n-=k
        before+=k
    need(tip()==before,'unexpected tip')
    say('mined, daemon',before)
    return before

class Plan:
    def __init__(s,mode='ok'):
        s.mode=mode
        s.allow=threading.Event()
        s.start=clock()
        s.ops=Counter()
        s.ports=Counter()
        s.block=0
        s.sent=0
        s.down=0
        s.lag=False
        s.replied=None
    def release(s,delay):
        s.start=clock()
        def do(): time.sleep(delay); s.allow.set()
        threading.Thread(target=do,daemon=True).start()
    def t(s):return round(clock()-s.start,2)
plan=Plan()
class Gate(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*args): pass
    def send(self,body,typ='application/json',code=200):
        self.send_response(code)
        self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)))
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        a=plan
        if self.path=='/ban': return self.send(b'','text/plain')
        if self.path!='/health':return self.send(b'','text/plain',404)
        if not a.allow.wait(160):return
        data={'monero':{'clear':{'http://127.0.0.1:'+str(p):dict(available=True,last_height=1) for p in [18081,18089]}}}
        a.replied=a.t()
        say('directory reply',a.replied)
        self.send(json.dumps(data).encode())
    def do_POST(self):
        a=plan
        port=self.server.server_port
        body=self.rfile.read(int(self.headers.get('Content-Length',0)))
        path=self.path
        op=path
        if path=='/json_rpc':op=json.loads(body)['method']
        a.ops[op]+=1; a.ports[port]+=1
        if a.ports[port]==1:say('first RPC',port,op,a.t())
        if a.down>clock() and port!=34568:
            self.close_connection=True
            return
        if 'getblocks.bin' in op or 'get_blocks.bin' in op or 'gethashes.bin' in op or 'get_hashes.bin' in op:
            a.block+=1
            # epee portable storage object. Request smaller, valid batches for the fault tests.
            if a.mode in ('slow','drop','stall') and 'hashes' not in op:
                key=b'\x0fmax_block_count\x05'
                if key in body:
                    pos=body.index(key)+len(key)
                    body=body[:pos]+struct.pack('<Q',42)+body[pos+8:]
                elif body[:4]==bytes.fromhex('01110101') and (body[9]&3)==0:
                    body=body[:9]+bytes([body[9]+4])+body[10:]+key+struct.pack('<Q',42)
                else:say('no batch control')
            if a.mode=='drop' and a.block==5:
                say('break transport at batch',a.block,a.t())
                a.down=clock()+8; self.close_connection=True
                return
            if a.mode=='slow' and a.block<=9:
                say('delay batch',a.block,a.t())
                time.sleep(9)
            if a.mode=='stall' and a.block==4:
                say('hold batch',a.block,a.t()); time.sleep(66);say('resume',a.t())
        code,data,typ=post(path,body,self.headers.get('Content-Type','application/json'))
        if a.lag and op in ('get_info','getinfo','/get_info','/getinfo'):
            obj=json.loads(data);r=obj.get('result',obj)
            r.update(target_height=r['height']+200,synchronized=False,busy_syncing=True)
            data=json.dumps(obj).encode()
            say('report daemon behind',r['height'],r['target_height'],a.t())
        if op in ['/sendrawtransaction','/send_raw_transaction','send_raw_transaction']:
            a.sent+=1
            say('relay',a.sent,json.loads(data).get('status'))
        self.send(data,typ,code)
class Server(http.server.ThreadingHTTPServer):
    def handle_error(self,*args): pass
servers={}
def listen(port):
    server=servers[port]=Server((NODEIP,port),Gate)
    threading.Thread(target=server.serve_forever,daemon=True).start()
def start_chain():
    p=start([SOURCE/'monerod','--regtest','--offline','--fixed-difficulty','1','--non-interactive','--no-igd','--no-zmq','--data-dir',ROOT/'chain','--rpc-bind-ip',NODEIP,'--rpc-bind-port','28081','--p2p-bind-ip',NODEIP,'--p2p-bind-port','28082','--log-file',ROOT/'chain.log'],'chain.out')
    def up():
        need(p.poll()==None,'monerod exited')
        try:return tip()
        except OSError:return None
    say('regtest',until(up,45,'chain start'))
    return p
