#!/usr/bin/env python3
"""Local IPC client of neroshopd, run inside the network namespace of one person. One JSON command per line on stdin.
Same framing as cloud/images.py. The answer to "get" is timed here, next to the daemon."""
import base64, hashlib, json, socket, sys, time
sys.path.insert(0, sys.argv[1])
from message_pb2 import DhtMessage

conn = None
def read(n):
    d = b''
    while len(d) < n:
        x = conn.recv(n - len(d))
        if not x: raise OSError('closed by neroshopd')
        d += x
    return d
def request(method, args, timeout):
    global conn
    if conn is None: conn = socket.create_connection(('127.0.0.1', 50880), 10)
    conn.settimeout(timeout)
    msg = DhtMessage(); msg.query.version, msg.query.query, msg.query.tid = '1.0', method, 'test'; msg.query.args.update(args)
    try:
        conn.sendall(msg.SerializeToString())
        header = read(1); length = 0
        for shift in range(0, 28, 7):
            header += read(1); length |= (header[-1] & 127) << shift
            if header[-1] < 128: break
        return DhtMessage.FromString(header + read(length))
    except OSError:
        conn.close(); conn = None; raise # a late answer must not end up at the next request
for line in sys.stdin:
    q = json.loads(line); out = {}; began = time.time()
    try:
        if q['do'] == 'hold': request('ping', {}, 30)
        elif q['do'] == 'providers':
            r = request('get_providers', {'key': q['key']}, 60)
            out['peers'] = [] if r.HasField('error') else [p.address for p in r.response.response.nodes]
        elif q['do'] == 'record': # a listing as the node has it, without asking others
            r = request('get', {'key': q['key'], 'local': '1'}, 30)
            out['value'] = '' if r.HasField('error') else r.response.response.data.get('value', '')
            out['found'] = bool(out['value'])
        elif q['do'] == 'fetch': # asks the network, as a program does that wants to show the record
            r = request('get', {'key': q['key']}, 120)
            out['found'] = not r.HasField('error') and bool(r.response.response.data.get('value', ''))
        elif q['do'] == 'put':
            r = request('put', {'key': q['key'], 'value': q['value']}, 60)
            out['code'] = r.error.code if r.HasField('error') else 0
        elif q['do'] == 'get':
            r = request('get', {'key': q['key'], **({'local': '1'} if q.get('local') else {})}, 760)
            data = b'' if r.HasField('error') else base64.b64decode(r.response.response.data.get('value', ''), validate=True)
            out.update(size=len(data), sha=hashlib.sha3_256(data).hexdigest() if data else '')
    except Exception as e: out['error'] = repr(e)
    out['seconds'] = round(time.time() - began, 2)
    print(json.dumps(out), flush=True)
