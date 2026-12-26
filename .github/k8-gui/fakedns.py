"""A SOCKS5 proxy and, behind it, a DNS-over-HTTPS resolver. Both on loopback, test only.
usage: fakedns.py <work dir>   (needs cert.pem, key.pem and addr there)"""
import http.server, pathlib, socket, ssl, struct, sys, threading

work = pathlib.Path(sys.argv[1])

def log(name, line):
    with open(work / name, 'a') as f:
        f.write(line + '\n')

class Resolver(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        query = self.rfile.read(int(self.headers['Content-Length']))
        labels, i = [], 12
        while query[i]:
            labels.append(query[i + 1:i + 1 + query[i]].decode()); i += 1 + query[i]
        name = '.'.join(labels)
        question = query[12:i + 5]
        address = (work / 'addr').read_text().strip()
        text = f'oa1:xmr recipient_address={address}; recipient_name=Test;'.encode()
        rdata = bytes([len(text)]) + text
        flags = 0x8180 if name.startswith('noad.') else 0x81A0
        body = struct.pack('>6H', 0, flags, 1, 1, 0, 0) + question + b'\xc0\x0c' + struct.pack('>HHIH', 16, 1, 60, len(rdata)) + rdata
        log('https.log', f'query {name} flags {flags:#06x}')
        self.send_response(200)
        self.send_header('Content-Type', 'application/dns-message')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

def pipe(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try: s.shutdown(socket.SHUT_RDWR)
            except OSError: pass

def recv(c, n):
    out = b''
    while len(out) < n:
        part = c.recv(n - len(out))
        if not part: raise ConnectionError
        out += part
    return out

def socks(c):
    try:
        _, n = recv(c, 2); recv(c, n); c.sendall(b'\x05\x00')
        _, _, _, atyp = recv(c, 4)
        if atyp == 3:
            host = recv(c, recv(c, 1)[0]).decode()
        else:
            host = socket.inet_ntop(socket.AF_INET if atyp == 1 else socket.AF_INET6, recv(c, 4 if atyp == 1 else 16))
        port = struct.unpack('>H', recv(c, 2))[0]
        log('socks.log', f'CONNECT atyp={atyp} {host}:{port}')
        if host != 'resolver.test.example':
            c.sendall(b'\x05\x04\x00\x01' + bytes(6)); c.close(); return
        u = socket.create_connection(('127.0.0.1', 8443))
        c.sendall(b'\x05\x00\x00\x01' + bytes(6))
        threading.Thread(target=pipe, args=(u, c), daemon=True).start()
        pipe(c, u)
    except (ConnectionError, OSError):
        c.close()

server = http.server.ThreadingHTTPServer(('127.0.0.1', 8443), Resolver)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(work / 'cert.pem', work / 'key.pem')
server.socket = ctx.wrap_socket(server.socket, server_side=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
l = socket.create_server(('127.0.0.1', 9052))
while True:
    c, _ = l.accept()
    threading.Thread(target=socks, args=(c,), daemon=True).start()
