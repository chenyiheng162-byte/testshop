#!/usr/bin/env python3
"""Hold one genuine IPC connection across GUI restarts, as in the lab."""
import json
import socket
import sys

sys.path.insert(0, sys.argv[1])
from message_pb2 import DhtMessage


def read(n):
    data = b''
    while len(data) < n:
        part = conn.recv(n - len(data))
        if not part:
            raise EOFError('daemon disconnected')
        data += part
    return data


with socket.create_connection(('127.0.0.1', 50880), 10) as conn:
    if json.loads(sys.stdin.readline()) != {'do': 'hold'}:
        raise ValueError('expected hold')
    msg = DhtMessage()
    msg.query.version, msg.query.query, msg.query.tid = '1.0', 'ping', 'test'
    conn.sendall(msg.SerializeToString())
    header, size = read(1), 0
    for shift in range(0, 28, 7):
        header += read(1)
        size |= (header[-1] & 127) << shift
        if header[-1] < 128:
            break
    else:
        raise ValueError('invalid IPC length')
    if not DhtMessage.FromString(header + read(size)).HasField('response'):
        raise RuntimeError('no ping reply')
    print('{}', flush=True)
    sys.stdin.read()
