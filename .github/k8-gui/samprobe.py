"""How long a real router takes to answer the two SAM calls the image service makes."""
import socket, time, secrets
def session(dest):
    s = socket.create_connection(('127.0.0.1', 7656)); s.settimeout(300); f = s.makefile('rwb')
    f.write(b'HELLO VERSION MIN=3.1 MAX=3.3\n'); f.flush(); f.readline()
    t = time.time()
    f.write(f'SESSION CREATE STYLE=STREAM ID=probe{secrets.token_hex(4)} DESTINATION={dest} i2cp.leaseSetEncType=4,0\n'.encode()); f.flush()
    try: line = f.readline()[:60]
    except OSError as e: line = repr(e)
    print(f'SAMPROBE session create took {time.time() - t:.1f}s: {line!r}', flush=True)
    s.close()
session('TRANSIENT SIGNATURE_TYPE=7')
