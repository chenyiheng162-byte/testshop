"""A pass-through in front of the IPC port of one neroshopd (test only): hold.py FLAG
While the file FLAG exists, a request that contains the key written in it waits here; everything else passes
unchanged. That is how a test lets one listing arrive late in a catalog that is already open."""
import os, socket, sys, threading, time

FLAG = sys.argv[1]
MARK = 36  # SO_MARK: our own connections are not redirected back to us

def held(data):
    try:
        with open(FLAG, 'rb') as f: key = f.read().strip()
    except OSError: return False
    return bool(key) and key in data

def rule(kind, data):
    """FLAG.slow = "key seconds": that request waits. FLAG.error = "key hex": a get for it is answered with these bytes"""
    try:
        with open(FLAG + '.' + kind) as f: key, value = f.read().split()
    except (OSError, ValueError): return None
    return value if key.encode() in data else None

def pump(src, dst, check):
    try:
        while True:
            data = src.recv(65536)
            if not data: break
            if check and (slow := rule('slow', data)): print('slow request', flush=True); time.sleep(float(slow))
            if check and b'get' in data and (error := rule('error', data)): print('error reply', flush=True); src.sendall(bytes.fromhex(error)); continue
            if check and held(data):
                print('holding one request', flush=True)
                while held(data): time.sleep(0.1)
                print('released', flush=True)
            dst.sendall(data)
    except OSError: pass
    for s in (src, dst):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass

def serve(client):
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, MARK, 1)
    try: server.connect(('127.0.0.1', 50880))
    except OSError: client.close(); return
    threading.Thread(target=pump, args=(server, client, False), daemon=True).start()
    pump(client, server, True)

listener = socket.socket()
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(('127.0.0.1', 50999)); listener.listen(64)
while True: threading.Thread(target=serve, args=(listener.accept()[0],), daemon=True).start()
