# Static Tor for Linux x86-64

The CMake option `NEROSHOP_BUNDLE_TOR` defaults to `OFF`. Enabling it builds
an extra executable alongside the client and daemon. It does not link Tor into
either program. The standalone build uses the same recipe and needs neither
Qt nor Monero.

## Sources

| Release archive | SHA-256 | Signed by |
| --- | --- | --- |
| [OpenSSL 3.5.10](https://github.com/openssl/openssl/releases/download/openssl-3.5.10/openssl-3.5.10.tar.gz) (LTS, supported until 2030-04-08) | `809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03` | OpenSSL release key `B146 647E ... 6169 2D40` |
| [libevent 2.1.13-stable](https://github.com/libevent/libevent/releases/download/release-2.1.13-stable/libevent-2.1.13-stable.tar.gz) | `f7e9383b8c0baa81b687e5b5eecc01beefaf1b19b64151d95ed61647fe7a315c` | Nick Mathewson `2133 BC60 ... 4607 B1FB` |
| [zlib 1.4](https://github.com/madler/zlib/releases/download/v1.4/zlib-1.4.tar.gz) | `02dd159783677a749c04adbdd02b55b8a2bcc7e054f51b76b549199a916ad584` | Mark Adler `5ED4 6A67 ... 58BC AFBA` |
| [Tor 0.4.9.18](https://archive.torproject.org/tor-package-archive/tor-0.4.9.18.tar.gz) | `d40321e3b9fadd8783e2c9d1606586592f2c65184b1c6e81d1fbe3fd586cdc59` | Tor release keys (signed checksum file) |

The digests are recorded in `pins.env`. An environment variable with the same
name (`OPENSSL_SHA256` and so on) overrides one. The script verifies all four
downloads before extraction and rejects binaries with an ELF interpreter or
dynamic dependencies.

When a version changes, update `build.sh` and `pins.env`, then run
`contrib/tor/verify-sources.sh`. It checks each upstream signature against the
fingerprints written in that script and compares the archive with the pin.
The zlib fingerprint has the weakest source: the key ID is registered on the
maintainer's GitHub account, and zlib.net does not print it.

The manual **Linux x86-64 Tor bundle** workflow runs the signature check and
the offline tests, builds from source and archives the `bin/tor` directory
with the licenses and source digests.

## Local build

Use a native Linux x86-64 host with Bash, CMake 3.16+, musl-gcc, GNU Make,
binutils, Perl, pkg-config, curl, CA certificates, tar, gzip and coreutils.
The bundle also carries
the copyright notice for the statically linked musl runtime. On hosts without
`/usr/share/doc/musl/copyright`, export `MUSL_COPYRIGHT` with the absolute
path to the matching notice before configuring. A build with the option on
requires network access for the source archives.

```sh
# Standalone, from the repository root
cmake -S contrib/tor -B build-tor
cmake --build build-tor
cmake --install build-tor --prefix "$PWD/stage" --component Tor

# Or, after preparing the regular NeroShop dependencies
cmake -S . -B build -DNEROSHOP_BUNDLE_TOR=ON
cmake --build build
cmake --install build --prefix "$PWD/stage"
```

Keep `bin/tor/tor` next to `bin/neroshop` and `bin/neroshopd` when
relocating the package. The separate user-supplied path is
`~/.config/neroshop/tor/tor`. Use a clean build and staging directory when
disabling the option so older bundles are not picked up.

Run `python3 tests/tor_bundle.py` offline. It uses a synthetic archive and
stand-ins for downloads, builds and ELF inspection. The Linux CI build is
needed to check the real upstream configure flags, linkage and install paths.

## Runtime on Linux

The GUI checks loopback ports 9050, 9150 and 9052 (the daemon default).
On POSIX it also checks ports recorded in live daemon Tor PID files under
`tor/data`, including when the default port was busy. It requests SOCKS5 with no authentication and checks Tor's HTTP diagnostic
on a second connection. This rejects a plain TCP server or generic SOCKS5
listener. It cannot authenticate a local process or prove that a circuit is
available. Bootstrap progress for an external listener is unknown.

If no listener is detected, the GUI looks for an executable in the user's
Tor directory, then in the application bundle. It does not run a copy
from the current working directory or download one at runtime. The GUI
keeps its own data under `tor/proxy` in the application configuration
directory. A busy SOCKS port is replaced with a free loopback port. If
another process takes it before Tor can bind, startup can fail. Use
**Retry Tor** in Settings after resolving the conflict.

The daemon still hosts the inbound onion services. It checks for a
managed second service on its requested port, then searches the same
user and package locations. To keep standalone installations working it
can also use `/usr/bin/tor` or `/usr/local/bin/tor` as a last resort. Each
launcher only stops a child it started. The user torrc is preserved.
Runtime options select the loopback SOCKS port and an automatic local
control port for the daemon. The GUI's own proxy has no control port.

In the GUI, prices, DiceBear and public wallet node lists wait for a proxy.
Selecting **Direct** explicitly allows direct requests until the next
launch or a switch back to Tor. Each price request has its own ten-second
deadline. Multiple providers can be tried. This setting does not configure
the Monero wallet RPC connection or an external browser.

## Runtime tests

Run these separately from the bundle build. They use synthetic children
and responses and never launch a real Tor or NeroShop daemon.

```sh
python3 tests/tor/manager.py             # POSIX, C++17 and Python 3.8+
python3 tests/tor/manager.py --loopback  # requires TCP bind on 127.0.0.1
QT_SELECT=qt5 sh tests/tor/proxy_qt.sh   # Linux Qt 5 development packages
```

The default manager test uses local socket pairs and simulated port
selection. The second test links the production TCP code. The Qt test
checks the routing and timeout paths and compiles the price adapters.
