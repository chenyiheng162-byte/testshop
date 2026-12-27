"""IPC subset of proto/message.proto. The DhtMessage oneof frames the stream."""
from io import BytesIO


def uint(n):
    parts = bytearray()
    while n >= 128:
        parts.append(128 | (n & 127))
        n >>= 7
    parts.append(n)
    return bytes(parts)


def field(number, payload):
    if isinstance(payload, str):
        payload = payload.encode()
    return uint(8 * number + 2) + uint(len(payload)) + payload


def query(method, args, tid):
    entries = (field(3, field(1, k) + field(2, v)) for k, v in args.items())
    return field(1, field(1, '1.0') + field(2, method) + b''.join(entries) + field(4, tid))


def read_uint(stream):
    value = 0
    for shift in range(0, 70, 7):
        byte = stream.read(1)
        if not byte:
            break
        value |= (byte[0] & 127) << shift
        if byte[0] < 128:
            return value
    raise ValueError('invalid protobuf varint')


def fields(payload):
    stream = BytesIO(payload)
    while stream.tell() < len(payload):
        key = read_uint(stream)
        if key % 8 == 0:
            value = read_uint(stream)
        elif key % 8 == 2:
            length = read_uint(stream)
            value = stream.read(length)
            if len(value) != length:
                raise ValueError('short protobuf field')
        else:
            raise ValueError('unexpected wire type')
        yield key >> 3, value


async def response(reader, tid):
    tag = await reader.readexactly(1)
    size = bytearray()
    for _ in range(4):
        size.extend(await reader.readexactly(1))
        if size[-1] < 128:
            break
    frame = await reader.readexactly(read_uint(BytesIO(size)))
    message = dict(fields(frame))
    if tag == b'\x1a':
        return message[1], {}
    if tag != b'\x12' or message.get(1) != b'1.0' or message.get(3) != tid.encode():
        raise ValueError('unexpected reply type, version or transaction ID')
    data = {}
    for number, payload in fields(message[2]):
        if number == 1:
            entry = dict(fields(payload))
            data[entry[1].decode()] = entry.get(2, b'').decode()
    return 0, data
