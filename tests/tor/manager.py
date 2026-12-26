#!/usr/bin/env python3
"""Offline POSIX tests. Only mock loopback endpoints and a synthetic child."""
import contextlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

LOOPBACK = "--loopback" in sys.argv
if LOOPBACK:
    sys.argv.remove("--loopback")
ROOT = Path(__file__).resolve().parents[2]
FAKE = r"""
import os, signal, socket, sys, time
from pathlib import Path
signal.alarm(10)
def arg(name):
    return sys.argv[sys.argv.index("--" + name) + 1]
here = Path(sys.argv[0]).parent
assert arg("RunAsDaemon") == "0"
assert int(arg("__OwningControllerProcess")) == os.getppid()
assert arg("Log") == "notice stdout"
mode = (here / "mode").read_text()
if mode == "ignore-term":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
with (here / "pid").open("a") as fp:
    print(os.getpid(), file=fp)
if mode == "retry":
    (here / "mode").write_text("ready")
    sys.exit(1)
host, port = arg("SocksPort").split(":")
assert host == "127.0.0.1"
live = (here / "loopback").exists()
if live:
    socks = socket.socket()
    socks.bind((host, int(port)))
    socks.listen()
if mode in ("daemon", "cancel"):
    assert arg("ControlPort") == "auto"
    assert arg("CookieAuthentication") == "1"
    assert Path(arg("PidFile")) == here / "data" / f"tor-{port}.pid"
    if mode == "cancel":
        time.sleep(9)
    (here / "hidden_service").mkdir()
    (here / "hidden_service" / "hostname").write_text("fixture.onion\n")
else:
    assert arg("ControlPort") == "0"
    assert Path(arg("DataDirectory")) == Path.cwd() / "user" / "proxy"
print("[notice] Bootstrapped 10% (conn_done)", flush=True)
if mode == "stall":
    print("[notice] Bootstrapped 1000% (invalid)", flush=True)
    time.sleep(9)
print("[notice] Bootstrapped 100% (done): Done", flush=True)
if mode == "exit":
    time.sleep(0.5)
    sys.exit(1)
if not live:
    time.sleep(9)
while True:
    conn, _ = socks.accept()
    with conn:
        if conn.recv(2048).startswith(b"GET "):
            conn.sendall(b"HTTP/1.0 501 Tor is not an HTTP Proxy\r\n\r\n")
        else:
            conn.sendall(b"\x05\x00")
"""


@contextlib.contextmanager
def listener(tor=False):
    if not LOOPBACK:
        yield 43199
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        sock.settimeout(0.1)
        stop = threading.Event()

        def serve():
            while not stop.is_set():
                try:
                    conn, _ = sock.accept()
                except socket.timeout:
                    continue
                with conn:
                    conn.settimeout(1)
                    msg = conn.recv(2048)
                    if msg == b"\x05\x01\x00":
                        conn.sendall(b"\x05\x00")
                    elif tor and msg.startswith(b"GET "):
                        conn.sendall(b"HTTP/1.0 501 Tor is not an HTTP Proxy\r\n\r\n")

        worker = threading.Thread(target=serve)
        worker.start()
        try:
            yield sock.getsockname()[1]
        finally:
            stop.set()
            worker.join()


class ProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.driver = Path(tmp.name) / "manager"
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-pthread",
                        "-Isrc", "-Iexternal/subprocess.h", "tests/tor/manager.cpp",
                        "src/core/network/tor_manager.cpp",
                        "src/core/network/tor_ports.cpp" if LOOPBACK else "tests/tor/mock_ports.cpp",
                        "-o", str(cls.driver)],
                       cwd=ROOT, check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="tor fixtures ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.user = self.root / "user"
        self.bundle = self.root / "bin" / "tor"
        self.user.mkdir()
        self.torrc = self.user / "torrc"
        self.torrc.write_text("# preserved\nSocksPort 1\n")
        self.port = 43200
        if LOOPBACK:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                self.port = sock.getsockname()[1]

    def install(self, directory, mode="ready"):
        directory.mkdir(parents=True, exist_ok=True)
        executable = directory / "tor"
        executable.write_text("#!" + sys.executable + "\n" + FAKE)
        executable.chmod(0o700)
        if LOOPBACK:
            (directory / "loopback").touch()
        (directory / "mode").write_text(mode)

    def check(self, mode="owned", has_tor=False):
        kind = "external" if mode == "external" or has_tor else ("busy" if self.port == 43199 else "free")
        out = subprocess.check_output([str(self.driver), mode, str(self.root), str(self.port)],
                                      cwd=self.root, timeout=8, text=True,
                                      env=dict(os.environ, FIXTURE_PORT=kind))
        self.assertEqual(self.torrc.read_text(), "# preserved\nSocksPort 1\n")
        for path in self.root.rglob("pid"):
            for pid in path.read_text().splitlines():
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(pid), 0)
        return out

    def test_launcher_lifetime(self):
        with subprocess.Popen([sys.executable, "-c", "pass"]) as child:
            child.wait(timeout=3)
            subprocess.run([str(self.driver), "launcher", str(child.pid), str(os.getpid())],
                           check=True, timeout=3)

    def test_existing(self):
        self.install(self.user)
        self.install(self.bundle)
        with listener(tor=True) as self.port:
            self.assertIn(f"external {self.port}", self.check("external"))
            # Stopping the proxy must leave the external listener alone.
            self.assertIn(f"external {self.port}", self.check("external"))
        self.assertFalse(list(self.root.rglob("pid")))

    def test_unrelated_socks_and_precedence(self):
        self.install(self.user)
        self.install(self.bundle)
        with listener() as self.port:
            out = self.check()
            self.assertIn("owned ", out)
            self.assertNotIn(f"owned {self.port}", out)
        self.assertTrue((self.user / "pid").exists())
        self.assertFalse((self.bundle / "pid").exists())

    def test_bundle(self):
        self.install(self.bundle)
        self.assertIn(f"owned {self.port}", self.check())
        self.assertTrue((self.bundle / "pid").exists())

    def test_non_executable_user_copy(self):
        self.install(self.user)
        self.install(self.bundle)
        (self.user / "tor").chmod(0o600)
        self.check()
        self.assertFalse((self.user / "pid").exists())
        self.assertTrue((self.bundle / "pid").exists())

    def test_forced_shutdown_keeps_proxy_config(self):
        self.install(self.user, "ignore-term")
        (self.user / "proxy").mkdir()
        config = self.user / "proxy" / "torrc"
        contents = "SocksPort 1\nControlPort 2\n"
        config.write_text(contents)
        self.check()
        self.assertEqual(config.read_text(), contents)

    def test_no_binary(self):
        self.install(self.root / "tor")  # never execute a working-directory copy
        self.check("fail")
        self.assertFalse(list(self.root.rglob("pid")))

    def test_no_bootstrap(self):
        self.install(self.user, "stall")
        self.check("stall")

    def test_exit(self):
        self.install(self.user, "exit")
        self.check("exit")

    def test_retry_after_exit(self):
        self.install(self.user, "retry")
        self.check("retry")
        self.assertEqual(len((self.user / "pid").read_text().splitlines()), 2)

    def test_stale_hostname_alone_is_not_an_onion_service(self):
        self.install(self.user, "daemon")
        (self.user / "hidden_service_1").mkdir()
        (self.user / "hidden_service_1" / "hostname").write_text("stale.onion")
        with listener(tor=True) as self.port:
            self.assertIn("owned ", self.check("daemon", has_tor=True))

    def test_malformed_owner(self):
        self.install(self.user, "daemon")
        (self.user / "hidden_service_1").mkdir()
        (self.user / "hidden_service_1" / "hostname").write_text("stale.onion")
        (self.user / "data").mkdir()
        with listener(tor=True) as self.port:
            pidfile = self.user / "data" / f"tor-{self.port}.pid"
            pidfile.write_text(f"{os.getpid()}oops")
            self.assertIn("owned ", self.check("daemon", has_tor=True))

    def test_managed_daemon_on_another_port(self):
        self.install(self.user)
        (self.user / "data").mkdir()
        with listener(tor=True) as custom:
            pidfile = self.user / "data" / f"tor-{custom}.pid"
            pidfile.write_text(f"{os.getpid()}\n")
            self.assertIn(f"external {custom}", self.check("external"))
        self.assertFalse((self.user / "pid").exists())

    def test_second_node(self):
        self.install(self.user, "daemon")
        (self.user / "hidden_service_1").mkdir()
        (self.user / "hidden_service_1" / "hostname").write_text("second.onion")
        (self.user / "data").mkdir()
        with listener(tor=True) as self.port:
            pidfile = self.user / "data" / f"tor-{self.port}.pid"
            pidfile.write_text(str(os.getpid()))
            self.assertIn(f"external {self.port}", self.check("reuse", has_tor=True))
        self.assertFalse((self.user / "pid").exists())

    def test_cancel_before_hostname(self):
        self.install(self.user, "cancel")
        self.check("cancel")

    def test_hidden_service(self):
        self.install(self.user, "daemon")
        with listener() as self.port:
            out = self.check("daemon")
            self.assertIn("owned ", out)
            self.assertNotIn(f"owned {self.port}", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
