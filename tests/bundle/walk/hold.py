"""The lab IPC relay, framed like ipc.py. Never log account or message bodies."""
import json
import pathlib
import select
import socket
import sys
import threading
import time

flag = pathlib.Path(sys.argv[1])
sys.path.insert(0, sys.argv[2])
from message_pb2 import DhtMessage

MARK = 36  # SO_MARK: our own connections bypass REDIRECT.
lock = threading.Lock()


def frame(sock):
    def read(n):
        data = bytearray()
        while len(data) < n:
            part = sock.recv(n - len(data))
            if not part:
                raise EOFError
            data.extend(part)
        return data
    header = read(1)
    size = 0
    for shift in range(0, 28, 7):
        header.extend(read(1))
        size |= (header[-1] & 127) << shift
        if header[-1] < 128:
            return bytes(header + read(size))
    raise ValueError('invalid IPC length')


def serve(client):
    with client, socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, MARK, 1)
        try:
            server.connect(('127.0.0.1', 50880))
            while True:
                # Propagate a daemon exit even while the GUI is idle.
                ready, _, _ = select.select([client, server], [], [])
                if server in ready:
                    return
                data = frame(client)
                query = DhtMessage.FromString(data).query
                action = ''
                if query.query in ('put', 'set', 'remove'):
                    value = json.loads(query.args['value']) if 'value' in query.args else {}
                    kind = value.get('metadata', '')
                    with lock:
                        if flag.exists() and flag.read_text().split()[0] == kind:
                            action = flag.read_text().split()[1]
                            flag.unlink()
                        print(query.query, kind, query.args.get('key', '-'), action or 'forward', flush=True)
                if action == 'reject':
                    error = DhtMessage()
                    error.error.code = 8  # StoreFailed
                    error.error.message = 'Test store failure'
                    client.sendall(error.SerializeToString())
                    continue
                server.sendall(data)
                reply = frame(server)
                if action in ('drop', 'hold'):
                    print('reply withheld', kind, flush=True)
                    if action == 'hold':
                        # The test kills this daemon while the GUI is awaiting the answer.
                        server.settimeout(35)
                        server.recv(1)
                    return
                if query.query == 'ping' or query.args.get('key') == 'status':
                    print('answered', query.query, flush=True)
                client.sendall(reply)
        except (EOFError, OSError):
            return


def listening():
    # A permanently open proxy would make a dead daemon look like a busy port.
    with open('/proc/net/tcp') as table:
        return any(line.split()[1] == '0100007F:%04X' % 50880 and line.split()[3] == '0A'
                   for line in table if len(line.split()) >= 4)


while True:
    while not listening():
        time.sleep(.05)
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('127.0.0.1', 50999))
        listener.listen(64)
        listener.settimeout(.2)
        while listening():
            try:
                client, _ = listener.accept()
            except socket.timeout:
                continue
            threading.Thread(target=serve, args=(client,), daemon=True).start()
