"""Drive packaged Qt clients. No QML evaluation and no raw UI/log exports."""
import base64
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import struct
import subprocess as sp
import time
import zlib

from packages import verify, unpack_windows, inventory
from results import check, Observation

WIN = os.name == "nt"
DIAGNOSTICS = {
    b"error while loading shared libraries": "missing shared library",
    b"cannot open shared object": "unresolved dependency",
    b"not found": "file or dependency not found",
    b"could not load the qt platform": "platform plugin failed",
    b"no qt platform plugin": "platform initialization failed",
    b"failed to load component": "QML root failed",
    b"module is not installed": "missing QML module",
    b"cannot load library": "Qt plugin load failure",
    b"is not installed": "missing module",
    b"cannot be loaded": "plugin cannot be loaded",
    b"failed to create opengl": "OpenGL initialization failed",
    b"could not open the local database": "database startup failed",
    b"could not start neroshopd": "daemon startup failed",
    b"tor bootstrap timeout": "Tor timeout",
    b"failed to bind": "bind failure",
    b"referenceerror": "QML ReferenceError",
    b"typeerror": "QML TypeError",
    b"terminate called": "unhandled exception",
    b"assertion": "assertion",
    b"bad network type": "wallet network rejected",
    b"cannot find": "loader lookup failed",
    b"err:module:import_dll": "missing Windows import",
    b"wallet sync failed": "wallet sync failed",
}


def diagnostics(path):
    hits = {}
    with path.open("rb") as stream:
        for raw in iter(lambda: stream.read(65536), b""):
            for needle, category in DIAGNOSTICS.items():
                n = raw.lower().count(needle)
                if n:
                    hits[category] = hits.get(category, 0) + n
    return hits


def wait(fn, reason, seconds=60, step=.4):
    end = time.monotonic() + seconds
    while True:
        v = fn()
        if v:
            return v
        check(time.monotonic() < end, "Timeout: " + reason)
        time.sleep(step)


def photo():
    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data
                + struct.pack(">I", zlib.crc32(name + data)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 200, 150, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x46\x82\xb4" * 200) * 150))
            + chunk(b"IEND", b""))


class Window:
    def __init__(self, side, evidence):
        self.side, self.ev = side, evidence
        self.wine = side == "windows" and not WIN
        self.process = self.sock = self.stream = None
        self.password = secrets.token_hex(16)
        self.name = "Beta" + side
        self.log = Path("session.raw").absolute()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.upper().startswith(("STAGENET_", "CROSS_RPC_", "GITHUB_", "ACTIONS_", "RUNNER_", "GH_", "QT_", "QML"))
                    and not k.upper().endswith("_PROXY")}
        self.env.update(QT_DEBUG_PLUGINS="1", QSG_RENDER_LOOP="basic",
                        QT_QUICK_BACKEND="software", QT_OPENGL="software", LANG="C.UTF-8")
        if WIN:
            self.env["PATH"] = os.pathsep.join([os.environ["SystemRoot"] + r"\System32",
                                                os.environ["SystemRoot"]])
        if self.wine:
            self.env.update(WINEPREFIX=str(Path("prefix").absolute()), WINEARCH="win64",
                            WINEDLLOVERRIDES="mscoree,mshtml=", WINEDEBUG="err+module")
        self.prefix = ["/usr/lib/wine/wine64"] if self.wine else []

    def prepare(self, package_dir, plugin):
        with self.ev.step("package") as row:
            try:
                package, row["sha256"] = verify(package_dir, self.side)
            except ValueError as exc:
                raise Observation(str(exc)) from None
        with self.ev.step("unpack") as row, self.log.open("ab") as log:
            try:
                if self.side == "linux":
                    image = Path("bundle.AppImage").absolute()
                    shutil.copyfile(package, image)
                    image.chmod(0o700)
                    sp.run([image, "--appimage-extract"], check=True, timeout=90, stdout=log, stderr=log)
                    root = Path("squashfs-root").absolute()
                    inventory(root, ["AppRun", "usr/bin/neroshop", "usr/bin/neroshopd",
                                     "usr/bin/tor/tor", "usr/plugins/platforms/libqxcb.so",
                                     "usr/qml/QtQuick/Controls.2/qmldir"])
                    self.binary = root / "AppRun"
                    self.daemon = root / "usr/bin/neroshopd"
                    dest = root / "usr/plugins/generic/libcross.so"
                    self.cfg = Path.home() / ".config/neroshop"
                    docs = Path.home()
                else:
                    unpack_windows(package, Path("unpacked"))
                    root = Path("unpacked/neroshop").absolute()
                    inventory(root, ["neroshop.exe", "neroshopd.exe", "tor/tor.exe",
                                     "platforms/qwindows.dll", "Qt5Core.dll", "Qt5Quick.dll"])
                    self.binary, self.daemon = root / "neroshop.exe", root / "neroshopd.exe"
                    dest = root / "generic/cross.dll"
                    if self.wine:
                        sp.run(self.prefix + ["wineboot.exe", "-i"], check=True, env=self.env,
                               timeout=90, stdout=log, stderr=log)
                        user = Path(self.env["WINEPREFIX"]) / "drive_c/users" / os.environ["USER"]
                        docs = user / "Documents"
                        self.cfg = user / "AppData/Local/neroshop"
                    else:
                        import ctypes
                        ctypes.windll.kernel32.SetErrorMode(0x8003)
                        docs = Path(os.environ["CROSS_DOCS"])
                        self.cfg = Path(os.environ["LOCALAPPDATA"]) / "neroshop"
                check(not dest.exists(), "Unexpected observer in package")
                dest.parent.mkdir(exist_ok=True)
                shutil.copyfile(plugin / "generic" / dest.name, dest)
                self.wallet = docs / "neroshop/wallet" / (self.name + ".keys")
                check(not self.cfg.exists() and not self.wallet.parent.exists(), "Profile not clean")
                self.cfg.mkdir(parents=True)
                row["launcher"] = self.binary.name
            except ValueError as exc:
                raise Observation(str(exc)) from None

    def configure(self, pair, node):
        # Never start the default public wallet auto-connect path.
        (self.cfg / "neroshop.conf").write_text(
            "[monero]\ndaemon\\node_type=1\ndaemon\\auto_sync=" + ("true" if node else "false") + "\n")
        if pair:
            (self.cfg / "settings.json").write_text('{"experimental_escrow":true}')

    def running(self):
        rc = self.process.poll()
        if rc is not None:
            issue = {0xC0000135: "DLL not found", 0xC0000139: "Missing DLL entry point",
                     0xC000007B: "Invalid image format"}.get(rc & 0xffffffff, "Window exited")
            raise Observation(f"{issue} ({rc})")

    def ask(self, op, optional=False, **kw):
        self.running()
        self.sock.sendall((json.dumps(dict(kw, op=op, token=self.token)) + "\n").encode())
        raw = self.stream.readline(8 << 20)
        check(raw.endswith(b"\n"), "Observer disconnected")
        reply = json.loads(raw)
        if not optional:
            check(reply.get("ok") is True, "Observer rejected " + op + ": " + reply.get("error", ""))
        return reply

    def healthy(self):
        d = self.ask("dialog")
        check(not d["visible"], "Dialog: " + d["reason"])

    def recover_wallet(self):
        # The wallet retries sync by itself. Only dismiss the expected
        # network warning, never a payment or signing dialog.
        def recovered():
            dialog = self.ask("dialog")
            if dialog["visible"]:
                check(dialog["reason"] in ("Wallet sync failed.", "Still waiting for the node."),
                      "Unexpected wallet dialog during recovery")
                self.ask("click", type="Button", text="Close")
                wait(lambda: not self.ask("dialog")["visible"], "dismiss sync warning", 10)
                return False
            state = self.ask("wallet")
            return state["connected"] and state["synced"] and state["daemon_synced"]
        wait(recovered, "wallet resync after outage", 150, 2)

    def shot(self, name):
        time.sleep(.35)
        data = base64.b64decode(self.ask("shot")["png"], validate=True)
        check(data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) > 64, "Invalid Qt capture")
        (self.ev.root / (name + ".png")).write_bytes(data)

    def find(self, **q):
        self.healthy()
        return self.ask("find", **q)["found"]

    def control(self, target=None, nth=0, seconds=50, enabled=True, **q):
        if target:
            q["id"] = target

        def locate():
            items = self.find(**q)
            if len(items) > nth and (not enabled or items[nth]["enabled"]):
                return items[nth]
        # Report only fixed selector names and short labels, never field contents.
        label = q.get("id") or q.get("placeholder") or q.get("type") or "control"
        if "text" in q and len(q["text"]) < 60:
            label += " " + q["text"]
        item = wait(locate, "missing or disabled " + label, seconds)
        if not item["whole"]:
            self.ask("reveal", nth=nth, **q)
            wait(lambda: (locate() or {}).get("whole"), "scroll to control", 6)
        return dict(q, nth=nth)

    def click(self, target=None, **q):
        self.ask("click", **self.control(target, **q))
        time.sleep(.55)

    def fill(self, target, value, nth=0):
        query = self.control(target, nth=nth)
        self.ask("reveal", **query)
        time.sleep(.25)
        self.ask("type", value=value, **query)
        time.sleep(.2)

    def file(self, path):
        value = str(path.absolute())
        if self.wine:
            value = "Z:" + value.replace("/", "\\")
        wait(lambda: self.ask("file", value=value, optional=True)["ok"], "Qt file dialog", 15)

    def open(self):
        with socket.socket() as local:
            local.bind(("127.0.0.1", 0))
            endpoint = local.getsockname()
        self.token = secrets.token_hex(24)
        env = dict(self.env, CROSS_TOKEN=self.token, CROSS_PORT=str(endpoint[1]))
        if self.side == "windows":
            self.own_daemon(env)
        command = self.prefix + [str(self.binary), "-plugin", "cross"]
        if self.side == "windows":
            command += ["-platform", "windows:dialogs=none"]
        with self.log.open("ab") as log:
            self.process = sp.Popen(command, env=env, cwd=self.binary.parent,
                                    stdin=sp.DEVNULL, stdout=log, stderr=log)

        def attach():
            self.running()
            try:
                return socket.create_connection(endpoint, timeout=2)
            except OSError:
                return None
        self.sock = wait(attach, "Qt observer startup", 65)
        self.sock.settimeout(90)
        self.stream = self.sock.makefile("rb")
        self.control("newUserButton")
        self.ask("resize", w=1400, h=1050)
        self.control("loginButton", seconds=95)
        time.sleep(2)  # Clicks sent right after the window appears can get lost

    def own_daemon(self, env):
        """Diagnosis only: the published daemon throws while logging to NUL, so log to a file."""
        time.sleep(4)
        with socket.socket() as local:
            try:
                local.bind(("127.0.0.1", 50880))
            except OSError:
                return
        with self.log.open("ab") as log:
            sp.Popen(self.prefix + [str(self.daemon)], env=env, cwd=self.daemon.parent,
                     stdin=sp.DEVNULL, stdout=log, stderr=log)
        time.sleep(3)

    def disconnect(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        if self.sock:
            self.sock.close()
            self.sock = None

    def close(self, force=False):
        self.running()
        if force:
            self.process.kill()
        else:
            self.ask("close")
        self.disconnect()
        try:
            rc = self.process.wait(timeout=40)
        except sp.TimeoutExpired:
            self.stacks()
            raise
        check((rc != 0) if force else (rc == 0), f"Unexpected window exit ({rc})")
        return rc

    def stacks(self):
        gdb = os.environ.get("CROSS_GDB")
        if not WIN or not gdb:
            return
        began = time.monotonic()
        with (self.ev.root / "close-stack.txt").open("wb") as out:
            sp.run([gdb, "-p", str(self.process.pid), "-batch", "-ex", "set pagination off",
                    "-ex", "info sharedlibrary", "-ex", "thread apply all bt 40", "-ex", "detach"],
                   stdin=sp.DEVNULL, stdout=out, stderr=out, timeout=120)
        try:
            self.process.wait(timeout=300)
            self.ev.data["exit_after_seconds"] = round(40 + time.monotonic() - began, 1)
        except sp.TimeoutExpired:
            self.ev.data["exit_after_seconds"] = "over 340"

    def daemon_log(self):
        """Network lines of the application's own log, with addresses and ids removed."""
        log = getattr(self, "cfg", None) and self.cfg / "neroshop.log"
        if not log or not log.is_file():
            return []
        keep = re.compile(r"RECEIVED|SENT|Accepted incoming|Connection to peer|Recv error|send_query|"
                          r"send_tor_reply|handle_tor|on_ping|on_map|routing table|add_node|Provider|"
                          r"No answer|Dead Tor|select\(\)|Listening|heartbeat|is dead|[Ii]nactive")
        lines = [line for line in log.read_text("utf8", errors="replace").splitlines() if keep.search(line)]
        return [re.sub(r"[A-Za-z0-9+/=]{24,}", "<id>", line)[:200] for line in lines[-250:]]

    def cleanup(self):
        self.disconnect()
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=10)
        if self.log.exists():
            self.ev.data.setdefault("diagnostics", {})[self.name] = diagnostics(self.log)
            if self.process:
                self.ev.data.setdefault("last_exit", {})[self.name] = self.process.poll()
            self.ev.save()

    def login(self):
        check(self.wallet.is_file(), "Wallet keys missing after restart")
        self.click("walletFileBrowseButton")
        try:
            self.file(self.wallet)
        except Observation:
            self.click("walletFileBrowseButton")
            self.file(self.wallet)
        wait(lambda: self.find(id="walletFileField", has=self.wallet.name), "selected wallet file")
        self.fill("walletPasswordRestoreField", self.password)
        self.click("loginButton")
        self.authenticated()

    def authenticated(self):
        self.control("walletButton", seconds=95)
        state = self.ask("ping")
        check(state["logged"] and state["connected"] is True, "No logged-in wallet with IPC")

    def account(self):
        with self.ev.step("open", self.shot):
            self.open()
        self.register()
        with self.ev.step("close") as row:
            self.shot("close")
            row["shot"] = "close.png"
            row["exit"] = self.close()
        with self.ev.step("reopen", self.shot):
            self.open()
        with self.ev.step("login", self.shot):
            self.login()

    def register(self, extra=False):
        def stage(name):
            return nullcontext({}) if extra else self.ev.step(name, self.shot)
        with stage("create"):
            self.click("newUserButton")
            time.sleep(1)
            if not self.find(id="walletNameField"):
                self.click("newUserButton")  # A second window can miss the first click
            self.fill("walletNameField", self.name)
            self.fill("walletPasswordField", self.password)
            self.fill("walletPasswordConfirmField", self.password)
        with stage("seed") as row:
            self.click("generateKeysButton")
            self.control("walletPageNextButton")
            self.ask("reveal", id="walletSeedDisplay")
            wait(lambda: self.ask("seed")["shown"] == 25, "25 visible seed positions", 20)
            meta = self.ask("seed")
            check(meta["count"] == meta["shown"] == 25, "Unexpected seed layout")
            row["visible_words"] = meta["shown"]
            check(self.wallet.is_file(), "No new wallet file")
        with stage("register"):
            self.click("walletPageNextButton")
            self.fill("optNameField", self.name)
            self.click("registerButton")
            self.authenticated()
