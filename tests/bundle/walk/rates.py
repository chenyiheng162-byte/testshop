"""Stands in for api.coinmarketcap.com inside the network namespace of one window. SIMULATED fixed prices.
Answers only while the file given as the third argument exists, so a test can take the quote away and bring it back."""
import http.server, json, os, socketserver, ssl, sys, urllib.parse
cert, key, flag, *unix = sys.argv[1:]
XMR = {'2781': 200.0, '2790': 180.0, '328': 1.0}  # 1 XMR = ? USD, EUR, XMR
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        u = urllib.parse.urlparse(s.path); q = urllib.parse.parse_qs(u.query)
        price = XMR.get(q.get('convertId', [''])[0]) if q.get('id', [''])[0] == '328' and os.path.exists(flag) else None
        body = json.dumps({'data': [{'quotes': [{'price': price}]}]} if price else {}).encode()
        s.send_response(200 if price else 503); s.send_header('Content-Type', 'application/json'); s.send_header('Content-Length', str(len(body))); s.end_headers(); s.wfile.write(body)
    def log_message(s, *a): pass
class Unix(socketserver.ThreadingMixIn, socketserver.UnixStreamServer): daemon_threads = True
# the socket file is where ./faketor sends this host once a window uses its Tor proxy
server = Unix(unix[0], H) if unix else http.server.ThreadingHTTPServer(('127.0.0.1', 443), H)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(cert, key)
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
