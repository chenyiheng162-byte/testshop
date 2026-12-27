import select, socket, sys
up = socket.create_connection(("127.0.0.1", int(sys.argv[2])))
srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", int(sys.argv[1])))
srv.listen(16)
clients = []
current = None  # the client that sent the last request gets the next reply
while True:
    for s in select.select([srv, up] + clients, [], [])[0]:
        if s is srv:
            clients.append(srv.accept()[0])
        elif s is up:
            try:
                data = up.recv(65536)
            except ConnectionError:
                data = b""
            if not data:  # the daemon dropped the idle connection; open another
                print("relay: daemon closed the connection, reconnecting", flush=True)
                up.close()
                up = socket.create_connection(("127.0.0.1", int(sys.argv[2])))
                continue
            if current:
                current.sendall(data)
        else:
            try:
                data = s.recv(65536)
            except ConnectionError:
                data = b""
            if data:
                current = s
                up.sendall(data)
            else:
                clients.remove(s)
                if s is current:
                    current = None
