"""Stands where a SAM bridge would be and only records who knocks. usage: samlog.py <log>"""
import socket, sys
l = socket.create_server(('127.0.0.1', 7656))
while True:
    c, _ = l.accept()
    c.settimeout(2)
    try: first = c.recv(200)
    except OSError: first = b''
    with open(sys.argv[1], 'a') as f:
        f.write(f'connection {first!r}\n')
    c.close()
