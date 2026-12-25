#!/usr/bin/env python3
"""Runs a seed node and a few neroshopd nodes on one computer and prints who found whom.

    python3 tools/netlab/netlab.py build/neroshopd                  # private i2pd network
    python3 tools/netlab/netlab.py build/neroshopd --network java   # private Java I2P network
    python3 tools/netlab/netlab.py build/neroshopd --network tor    # the real Tor network, own seed node

Needs Linux, Docker and Python 3. See README.md in this folder.
"""
import argparse, base64, hashlib, io, os, pathlib, pwd, re, shutil, subprocess, sys, tarfile, tempfile, threading, time
from datetime import datetime, timezone

I2PD_IMAGE = "purplei2p/i2pd@sha256:08846d92c2679a3cb0de761025ff34541f4181b1a0eb251a2e3375e359087e5b"  # 3.0.0
JAVA_IMAGE = "geti2p/i2p:i2p-2.14.1@sha256:a2569d38e31f56934c6b2c6842ad1b0f1435218645140532ddf5ec0a51dd1e29"
LABEL = "neroshop-netlab"
SUBNET = "10.77.0"  # only used inside the private network

# Own network id, no reseeding: these routers cannot talk to the public I2P network
JAVA_ROUTER_CONFIG = """i2np.allowLocal=true
i2np.bandwidth.inboundKBytesPerSecond=9760
i2np.bandwidth.outboundKBytesPerSecond=9760
i2np.ipv4.firewalled=false
i2np.ipv6.firewalled=false
i2np.lastIPv6Firewalled=false
i2np.upnp.enable=false
i2np.ntcp.port=12345
i2np.udp.port=12345
i2np.udp.internalPort=12345
i2cp.hostname=127.0.0.1
i2p.reseedURL=https://localhost:3333/foo
i2p.dir.base=/i2p
i2p.dir.config=/i2p/.i2p
router.blocklist.enable=false
router.floodfillParticipant={floodfill}
router.networkID=99
router.newsRefreshFrequency=0
router.rebuildKeys=false
router.rejectStartupTime=20000
router.reseedDisable=true
router.sharePercentage=80
router.sybilFrequency=0
router.updateDisabled=true
routerconsole.welcomeWizardComplete=true
time.disabled=true
time.sntpServerList=localhost
"""
JAVA_SAM_CONFIG = """clientApp.0.args=sam.keys 127.0.0.1 7656 i2cp.tcp.host=127.0.0.1 i2cp.tcp.port=7654
clientApp.0.main=net.i2p.sam.SAMBridge
clientApp.0.name=SAM application bridge
clientApp.0.startOnLoad=true
"""

started = time.time()


def say(*args):
    print(f"[{time.time() - started:5.0f}s]", *args, flush=True)


def docker(*args, check=True, **kwargs):
    result = subprocess.run(["docker", *map(str, args)], capture_output=True, **kwargs)
    if check and result.returncode != 0:
        sys.exit(f"docker {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result


def clean_up():
    for kind, remove in (("container", ["rm", "-f", "-v"]), ("network", ["network", "rm"])):
        listing = ["ps", "-aq"] if kind == "container" else ["network", "ls", "-q"]
        ids = docker(*listing, "--filter", f"label={LABEL}", check=False).stdout.decode().split()
        if ids:
            docker(*remove, *ids, check=False)


def wait_for(condition, seconds, step=1.0):
    end = time.time() + seconds
    while True:
        if condition():
            return True
        if time.time() > end:
            return False
        time.sleep(step)


# --- routers ---------------------------------------------------------------

def copy_in(container, folder, files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(content), 0o644, int(time.time())
            tar.addfile(info, io.BytesIO(content))
    docker("cp", "-", f"{container}:{folder}", input=data.getvalue())


def copy_out(container, path):
    result = docker("cp", f"{container}:{path}", "-", check=False)
    if result.returncode != 0:
        return b""
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as tar:
        return tar.extractfile(tar.getmembers()[0]).read()


class Routers:
    """Every node gets a router of its own, the others only carry tunnels."""

    def __init__(self, kind, count):
        self.java, self.count = kind == "java", count
        self.image = JAVA_IMAGE if self.java else I2PD_IMAGE
        self.data = "/i2p/.i2p" if self.java else "/data"

    name = staticmethod(lambda i: f"netlab-router{i}")
    ip = staticmethod(lambda i: f"{SUBNET}.{10 + i}")

    def create(self, i):
        floodfill = i >= self.count - 4
        options = ["create", "--name", self.name(i), "--label", LABEL, "--network", "netlab", "--ip", self.ip(i)]
        if self.java:
            docker(*options, "-e", "JVM_XMX=384m", "-e", "IP_ADDR=127.0.0.1", "-e", "EXT_PORT=12345", self.image)
            copy_in(self.name(i), self.data, {
                "router.config": JAVA_ROUTER_CONFIG.format(floodfill=str(floodfill).lower()).encode(),
                "clients.config.d/01-net.i2p.sam.SAMBridge-clients.config": JAVA_SAM_CONFIG.encode()})
        else:
            docker(*options, "--user", "0", "--entrypoint", "/usr/local/bin/i2pd", self.image,
                   "--datadir=/data", "--conf=/data/i2pd.conf", "--tunconf=/data/none", "--log=file",
                   "--logfile=/data/i2pd.log", "--loglevel=warn", "--netid=99", f"--host={self.ip(i)}", "--ipv4",
                   "--bandwidth=X", "--reseed.threshold=0", "--reseed.urls=https://127.0.0.1:1/",
                   "--reseed.yggurls=https://127.0.0.1:1/", "--nettime.enabled=false", "--ntcp2.port=12345",
                   "--ssu2.port=12345", "--http.enabled=false", "--httpproxy.enabled=false",
                   "--socksproxy.enabled=false", "--addressbook.enabled=false", "--upnp.enabled=false",
                   "--sam.enabled=true", "--sam.address=127.0.0.1", "--sam.port=7656", "--sam.portudp=7655",
                   *(["--floodfill"] if floodfill else []))
            copy_in(self.name(i), "/", {"data/i2pd.conf": b"nat = false\nreservedrange = false\n"})

    def start(self, settle):
        everyone = range(self.count)
        docker("network", "create", "--label", LABEL, "--internal", "--subnet", f"{SUBNET}.0/24", "netlab")
        for i in everyone:
            self.create(i)
        names = [self.name(i) for i in everyone]
        docker("start", *names)
        say(f"started {self.count} {'Java I2P' if self.java else 'i2pd'} routers, waiting for their addresses")
        infos = {}

        def published():
            for i in everyone:
                if i not in infos:
                    info = copy_out(self.name(i), f"{self.data}/router.info")
                    if self.ip(i).encode() in info:
                        infos[i] = info
            return len(infos) == self.count
        if not wait_for(published, 300, 3):
            sys.exit(f"routers without an address: {sorted(set(everyone) - set(infos))}")

        # There is nobody to reseed from, so every router gets the router infos of all others
        docker("stop", "-t", "60", *names)
        files = {}
        for i in everyone:
            info = copy_out(self.name(i), f"{self.data}/router.info") or infos[i]
            identity = 387 + int.from_bytes(info[385:387], "big")
            name = base64.b64encode(hashlib.sha256(info[:identity]).digest(), b"-~").decode()
            files[i] = {f"netDb/r{name[0]}/routerInfo-{name}.dat": info}
        for i in everyone:
            copy_in(self.name(i), self.data, {k: v for j in everyone if j != i for k, v in files[j].items()})
        docker("start", *names)
        if not wait_for(lambda: all(self.sam_is_up(i) for i in everyone), 180, 3):
            sys.exit("SAM did not come up on every router")
        say(f"all routers know each other, giving them {settle} s to build tunnels")
        time.sleep(settle)

    def sam_is_up(self, i):
        return any(local.endswith(":1DE8") and state == "0A" for local, _, state in self.sockets(i))

    def sockets(self, i):
        out = docker("exec", self.name(i), "cat", "/proc/net/tcp", "/proc/net/tcp6", check=False).stdout.decode()
        return [(f[1], f[2], f[3]) for f in map(str.split, out.splitlines()) if len(f) > 3 and ":" in f[1]]

    def session_is_open(self, i):
        """an established connection to the SAM port (7656 = 0x1DE8)"""
        return any(remote.endswith(":1DE8") and state == "01" for _, remote, state in self.sockets(i))


# --- nodes -----------------------------------------------------------------

class Node:
    """neroshopd with the libraries of this computer, but its own network, home and working directory"""

    def __init__(self, lab, name, router):
        self.lab, self.name, self.router = lab, name, router
        self.container = f"netlab-node-{name}"
        self.folder = lab.work / name
        (self.folder / "home").mkdir(parents=True)
        (self.folder / "run").mkdir()
        self.address = self.started = self.closed_after = None

    def run(self, name, command):
        """starts a command as the current user. It can read this computer, but only write to this node's folder"""
        network = "bridge" if self.lab.tor else f"container:{Routers.name(self.router)}"
        become = f"cd /mnt && exec setpriv --reuid {os.getuid()} --regid {os.getgid()} --clear-groups \"$@\""
        return docker("run", "-d", "--init", "-t", "--name", name, "--label", LABEL, "--network", network,
                      "--security-opt", "label=disable", "-v", "/:/host:ro", "--tmpfs", "/host/tmp",
                      "-v", f"{self.folder / 'home'}:/host/home", "-v", f"{self.folder / 'run'}:/host/mnt",
                      "--user", "0", "--entrypoint", "chroot", self.lab.image, "/host", "/bin/sh", "-c", become, "sh", *command)

    def start(self, binary, seed=None):
        shutil.copy(binary, self.folder / "run" / "neroshopd")
        os.chmod(self.folder / "run" / "neroshopd", 0o755)
        self.run(self.container, ["./neroshopd", "--network", "tor" if self.lab.tor else "i2p",
                                  *(["--seed-node", seed] if seed else [])])
        self.wait_until_ready()

    def restart(self, pause=10):
        self.stop()
        time.sleep(pause)
        docker("start", self.container)
        self.wait_until_ready()

    def stop(self):
        docker("stop", "-t", "10", self.container)

    def make_onion_address(self):
        """lets Tor create the hidden service keys without connecting to anything"""
        keys = self.folder / "home" / pwd.getpwuid(os.getuid()).pw_name / ".config/neroshop/tor/hidden_service"
        keys.parent.mkdir(parents=True)
        self.run("netlab-onion", ["tor", "-f", "/mnt/none", "--ignore-missing-torrc", "--DisableNetwork", "1",
                                  "--SocksPort", "0", "--DataDirectory", "/mnt/onion", "--HiddenServiceDir",
                                  f"/home/{keys.relative_to(self.folder / 'home')}", "--HiddenServicePort", "50881 127.0.0.1:50881"])
        if not wait_for(lambda: (keys / "hostname").exists(), 60):
            sys.exit("Tor did not create an address:\n" + docker("logs", "netlab-onion").stdout.decode(errors="replace"))
        docker("rm", "-f", "netlab-onion")
        return (keys / "hostname").read_text().strip()

    def wait_until_ready(self):
        self.started, self.closed_after = parse_time(self.inspect("{{.State.StartedAt}}")), None
        # The session or the hidden service is ready when the node prints its address
        wait_for(lambda: self.find(r"^Address: (\S+)") or not self.running(), 300)
        found = self.find(r"^Address: (\S+)")
        if found:
            self.address = found[-1][1].group(1)
        say(f"{self.name}: {self.address if found else 'did not get an address, ' + self.state()}")

    def inspect(self, what):
        return docker("inspect", "-f", what, self.container).stdout.decode().strip()

    def running(self):
        return self.inspect("{{.State.Running}}") == "true"

    def state(self):
        return "running" if self.running() else f"exited with {self.inspect('{{.State.ExitCode}}')}"

    def log(self):
        """(time, line) for every line since the last start"""
        lines = []
        for line in docker("logs", "-t", self.container).stdout.decode(errors="replace").splitlines():
            stamp, _, text = line.partition(" ")
            if re.match(r"\d{4}-\d\d-\d\dT", stamp):
                lines.append((parse_time(stamp), re.sub(r"\x1b\[[0-9;]*m|\r", "", text)))
        return lines

    def find(self, pattern, since=None):
        since = self.started if since is None else since
        return [(at, match) for at, line in self.log() if at >= since for match in [re.search(pattern, line)] if match]

    def found(self, peer):
        """seconds until this node had the peer in its routing table, counted from when both were started"""
        if not peer.address:
            return None
        lines = self.find(re.escape(peer.address) + " added to routing table")
        return max(0.0, lines[-1][0] - max(self.started, peer.started)) if lines else None

    def health_check(self, since):
        lines = self.find(r"health check completed in \d+ms, (\d+) failed, (\d+) succeeded", since)
        return (int(lines[-1][1].group(2)), int(lines[-1][1].group(1))) if lines else None

    def session(self):
        if not self.running():
            return self.state()
        if self.lab.tor:
            return "running"
        return "open" if self.closed_after is None else f"closed after {self.closed_after:.0f} s"


def parse_time(stamp):
    base, _, fraction = stamp.rstrip("Z").partition(".")
    return datetime.strptime(base, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp() + float("0." + (fraction[:6] or "0"))


# --- the test --------------------------------------------------------------

class Lab:
    def __init__(self, options):
        self.options, self.tor = options, options.network == "tor"
        self.image = JAVA_IMAGE if options.network == "java" else I2PD_IMAGE
        self.binary = pathlib.Path(options.neroshopd).resolve()
        self.out = pathlib.Path(options.out).resolve()
        self.work = pathlib.Path(tempfile.mkdtemp(prefix="netlab-"))
        self.routers, self.seed, self.nodes, self.rows, self.failed = None, None, [], [], 0
        self.done = threading.Event()
        self.wait = options.wait or (600 if self.tor else 120)
        text = subprocess.run([self.binary, "--help"], capture_output=True, text=True)
        if text.returncode != 0:
            sys.exit(f"{self.binary} --help failed:\n{text.stderr[-2000:]}")
        self.has_seed_option = "seed-node" in text.stdout

    def row(self, step, node, result, seconds=None, ok=None):
        self.failed += ok is False
        verdict = {True: "ok", False: "FAIL", None: ""}[ok]
        self.rows.append((step, node.name, result, "" if seconds is None else f"{seconds:.1f} s", node.session(), verdict))
        say(f"{step}: {node.name} {result} {self.rows[-1][3]} {verdict}")

    def start_node(self, node):
        """starts it with our seed node instead of the built-in ones"""
        if self.has_seed_option:
            return node.start(self.binary, self.seed_address)
        # Older builds only know the built-in addresses: put ours in their place, in a copy of the program
        pattern = rb"[a-z2-7]{56}\.onion" if self.tor else rb"[a-z2-7]{52}\.b32\.i2p"
        copy = self.work / "neroshopd-own-seed"
        copy.write_bytes(re.sub(pattern, self.seed_address.encode(), self.binary.read_bytes()))
        node.start(copy)

    def add(self, name):
        node = Node(self, name, len(self.nodes) + 1)
        self.nodes.append(node)
        self.start_node(node)
        return node

    def start_seed(self):
        self.seed = Node(self, "seed", 0)
        if self.tor:
            # The address has to be known before the first start, or the node would join the public network
            self.seed_address = self.seed.make_onion_address()
            self.start_node(self.seed)
        else:
            # It cannot reach the built-in seed nodes from here, so it just waits for others
            self.seed.start(self.binary)
            self.seed_address = self.seed.address
        if not self.seed.address:
            sys.exit("the seed node did not start:\n" + "\n".join(line for _, line in self.seed.log()[-30:]))

    def watch_sessions(self):
        misses = {}
        while not self.done.wait(5):
            for node in [self.seed, *self.nodes]:
                since = node.started
                if not node.address or not since or node.closed_after is not None:
                    continue
                misses[node.name] = 0 if self.routers.session_is_open(node.router) else misses.get(node.name, 0) + 1
                if misses[node.name] == 2 and node.running():  # not just between two samples
                    node.closed_after = time.time() - since - 5
                    say(f"{node.name}: the SAM session was closed")

    def expect_found(self, step, node, peers, ok=True):
        wait_for(lambda: all(node.found(p) is not None for p in peers) or not node.running(), self.wait)
        for peer in peers:
            seconds = node.found(peer)
            self.row(step, node, f"found {peer.name}" if seconds is not None else f"did not find {peer.name}", seconds,
                     (seconds is not None) if ok else None)

    def run(self):
        if not self.tor:
            self.routers = Routers(self.options.network, max(10, self.options.nodes + 5))
            self.routers.start(self.options.settle or (120 if self.routers.java else 60))
        self.start_seed()
        if not self.tor:
            threading.Thread(target=self.watch_sessions, daemon=True).start()
        time.sleep(120 if self.tor else 20)  # until the seed node can be reached

        a = self.add("a")
        time.sleep(10)
        b = self.add("b")
        self.expect_found("two nodes", b, [a])
        self.expect_found("two nodes", a, [b])
        for i in range(2, self.options.nodes):
            late = self.add(chr(ord("a") + i))
            self.expect_found("late node", late, [n for n in self.nodes if n is not late])
        others = [n for n in self.nodes if n is not b]

        b.restart()
        self.expect_found("b restarted", b, others)

        self.seed.stop()
        since = time.time()
        say(f"seed node stopped, waiting {self.options.hold} s")
        time.sleep(self.options.hold)
        step = "seed node gone"
        for node in [a, b, *others[1:]]:
            check = node.health_check(since)
            answered = "no health check" if check is None else f"{check[0]} of {sum(check)} peers answer"
            self.row(step, node, answered, None, check is not None and check[0] > 0 and check[1] == 0 and node.closed_after is None)

        last = others[-1]
        last.restart()
        # Not counted as a failure: nodes do not remember their peers yet
        self.expect_found(f"{last.name} restarted, no seed", last, [n for n in (a, b) if n is not last], ok=False)

    def report(self):
        header = ("step", "node", "result", "after", "process" if self.tor else "session", "")
        widths = [max(len(r[i]) for r in [header, *self.rows]) for i in range(len(header))]
        lines = [f"{self.options.network}, {self.binary.name}, {self.options.nodes} nodes and a seed node", ""]
        for r in [header, tuple("-" * w for w in widths), *self.rows]:
            lines.append("| " + " | ".join(cell.ljust(w) for cell, w in zip(r, widths)) + " |")
        text = "\n".join(lines)
        print("\n" + text + "\n", flush=True)
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "table.md").write_text(text + "\n")

    def save_logs(self):
        self.out.mkdir(parents=True, exist_ok=True)
        for node in ([self.seed] if self.seed else []) + self.nodes:
            log = docker("logs", "-t", node.container, check=False).stdout.decode(errors="replace")
            log = re.sub(r"[A-Za-z0-9~=-]{400,}", lambda m: m.group(0)[:12] + "...", log)  # keys
            (self.out / f"{node.name}.log").write_text(log)
        if self.routers and not self.routers.java:
            for i in range(self.routers.count):
                (self.out / f"router{i}.log").write_bytes(copy_out(Routers.name(i), "/data/i2pd.log"))
        say("logs are in", self.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("neroshopd", nargs="?", default="build/neroshopd", help="program to test (default: %(default)s)")
    parser.add_argument("--network", choices=["i2pd", "java", "tor"], default="i2pd", help="default: %(default)s")
    parser.add_argument("--nodes", type=int, default=3, choices=range(2, 9), metavar="2-8", help="without the seed node, default: %(default)s")
    parser.add_argument("--hold", type=int, default=420, metavar="S", help="how long to keep going without the seed node. "
                        "Nodes check their peers every 300 s, Java I2P closes a dead session after 360 s. Default: %(default)s")
    parser.add_argument("--wait", type=int, metavar="S", help="how long a node may take to find a peer (default: 120, Tor 600)")
    parser.add_argument("--settle", type=int, metavar="S", help="pause after the routers have started (default: 60, Java I2P 120)")
    parser.add_argument("--out", default="netlab-out", help="folder for the table and the logs (default: %(default)s)")
    options = parser.parse_args()
    if not sys.platform.startswith("linux"):
        sys.exit("netlab needs Linux")
    if not os.path.isfile(options.neroshopd):
        sys.exit(f"{options.neroshopd} not found, build neroshopd first")
    if options.network == "tor" and not shutil.which("tor"):
        sys.exit("tor is not installed")
    clean_up()  # what an interrupted run left behind
    lab = Lab(options)
    try:
        lab.run()
    except KeyboardInterrupt:
        say("interrupted")
        lab.failed += 1
    finally:
        lab.done.set()
        lab.save_logs()
        lab.report()
        clean_up()
        shutil.rmtree(lab.work, ignore_errors=True)
    sys.exit(1 if lab.failed else 0)


if __name__ == "__main__":
    main()
