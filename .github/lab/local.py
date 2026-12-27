"""Linux daemons with an asyncio SOCKS5 relay that knows only lab endpoints."""
import asyncio
import os
import resource
import signal
import socket
import subprocess
import time

import wire


def require_isolation():
    ns = os.readlink('/proc/self/ns/net')
    original = os.environ.get('LAB_PARENT_NET')
    if not original or original == ns or {s for _, s in socket.if_nameindex()} != {'lo'}:
        raise RuntimeError('run through run.sh in a fresh loopback-only network namespace')
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if hard != resource.RLIM_INFINITY and hard < 32768:
        raise RuntimeError('relay needs a file descriptor hard limit of at least 32768')
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 32768), hard))
    print('isolated network', ns, flush=True)


async def pipe(source, destination):
    while chunk := await source.read(65536):
        destination.write(chunk)
        await destination.drain()


async def connect_socks(client, reply, routes):
    # TorManager checks for external Tor by connecting then closing.
    start = await client.read(1)
    if not start:
        return
    if start + await client.readexactly(2) != b'\x05\x01\x00':
        raise ValueError('unexpected SOCKS greeting')
    reply.write(b'\x05\x00')
    if await client.readexactly(4) != b'\x05\x01\x00\x03':
        raise ValueError('expected SOCKS CONNECT with a hostname')
    length = (await client.readexactly(1))[0]
    host = (await client.readexactly(length)).decode('ascii')
    port = int.from_bytes(await client.readexactly(2), 'big')
    # The supplied name is a dictionary key. Never resolve it or dial the
    # supplied port directly. Keep dead nodes registered so TCP fails locally.
    if (host, port) not in routes:
        raise ValueError(f'unrecognized destination {host}:{port}')
    try:
        remote, request = await asyncio.open_connection(*routes[host, port])
    except OSError:
        reply.write(b'\x05\x05\x00\x01' + bytes(6))
        return

    reply.write(b'\x05\x00\x00\x01' + bytes(6))
    tasks = [asyncio.create_task(pipe(client, request)), asyncio.create_task(pipe(remote, reply))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        request.close()
        await asyncio.gather(*tasks, return_exceptions=True)


class LocalNetwork:
    def __init__(self, subnet):
        self.subnet = subnet
        self.routes = {}
        self.ipc = {}
        self.processes = {}
        self.listeners = []
        self.relays = set()
        self.rejected = []
        self.serial = 0

    async def relay(self, reader, writer):
        task = asyncio.current_task()
        self.relays.add(task)
        try:
            await connect_socks(reader, writer, self.routes)
        except (OSError, asyncio.IncompleteReadError):
            pass  # A process can be killed while connecting.
        except ValueError as exc:
            self.rejected.append(str(exc))
        finally:
            self.relays.discard(task)
            writer.close()

    def check(self):
        if self.rejected:
            raise RuntimeError(self.rejected[0])
        for index, process in self.processes.items():
            if process.poll() is not None:
                raise RuntimeError(f'node {index} exited with {process.returncode}, inspect daemon.log')

    async def wait_for_socket(self, address):
        until = time.monotonic() + 30
        while True:
            self.check()
            try:
                return await asyncio.open_connection(*address)
            except ConnectionRefusedError:
                if time.monotonic() >= until:
                    raise RuntimeError(f'no listener on {address}')
                await asyncio.sleep(0.05)

    def restart(self):
        # The seed immediately dials persisted contacts, including nodes
        # not yet relaunched. Register every known route before starting it.
        new = LocalNetwork(self.subnet + 8)
        for name, (ip, port) in self.routes.items():
            new.routes[name] = (f'127.2.{new.subnet}.{ip.split(".")[-1]}', port)
        return new

    async def start(self, index, binary, home, host, ipc_port, dht_port, socks_port):
        ip = f'127.2.{self.subnet}.{index + 1}'
        self.routes[host, dht_port] = (ip, dht_port)
        self.listeners.append(await asyncio.start_server(self.relay, '127.0.0.1', socks_port))
        env = dict(HOME=str(home.resolve()), LAB_IP=ip, LAB_IPC=str(ipc_port),
                   LAB_DHT=str(dht_port), PATH='/usr/bin:/bin')
        log_path = home / ('restart.log' if (home / 'daemon.log').exists() else 'daemon.log')
        with log_path.open('xb') as log:
            self.processes[index] = subprocess.Popen(
                [binary, '--network=tor', f'--socks-port={socks_port}'], env=env, cwd=home,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        # The hardcoded seed has no IPC server. A normal daemon exits two
        # seconds after losing its last client, so retain its IPC connection.
        if index == 0:
            _, writer = await self.wait_for_socket((ip, dht_port))
            writer.close()
        else:
            self.ipc[index] = ((ip, ipc_port), await self.wait_for_socket((ip, ipc_port)))

    async def request(self, index, method, args, timeout):
        address, (reader, writer) = self.ipc[index]
        self.serial += 1
        tid = str(self.serial)
        writer.write(wire.query(method, args, tid))
        await writer.drain()
        try:
            return await asyncio.wait_for(wire.response(reader, tid), timeout)
        except asyncio.TimeoutError:
            # Never let a late error (which has no tid) answer another key.
            await self.reconnect(index)
            raise

    async def reconnect(self, index):
        address, (_, writer) = self.ipc[index]
        writer.close()
        self.ipc[index] = (address, await self.wait_for_socket(address))

    async def exit_writer(self, index, interrupt):
        process = self.processes[index]
        if process.poll() is not None:
            raise RuntimeError(f'node {index} died before shutdown probe')
        start = time.monotonic()
        if interrupt:
            process.send_signal(signal.SIGINT)
        self.ipc.pop(index)[1][1].close()
        while process.poll() is None:
            if time.monotonic() - start >= 45:
                raise RuntimeError(f'node {index} still running after 45 seconds')
            await asyncio.sleep(0.05)  # Leave the relay running during shutdown.
        if process.returncode:
            raise RuntimeError(f'node {index} exited with {process.returncode}')
        del self.processes[index]
        return round(time.monotonic() - start, 6)

    async def kill(self, index):
        process = self.processes[index]
        if process.poll() is not None:
            raise RuntimeError(f'node {index} died before the scheduled outage')
        process.kill()
        process.wait(timeout=10)
        del self.processes[index]
        self.ipc.pop(index)[1][1].close()

    async def close(self):
        for listener in self.listeners:
            listener.close()
        for process in self.processes.values():
            if process.poll() is None:
                process.kill()
        for process in self.processes.values():
            process.wait(timeout=10)
        for _, connection in self.ipc.values():
            connection[1].close()
        for relay in list(self.relays):
            relay.cancel()
        await asyncio.gather(*list(self.relays), return_exceptions=True)
        for listener in self.listeners:
            await listener.wait_closed()
