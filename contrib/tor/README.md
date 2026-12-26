# Static Tor for Linux x86-64

The CMake option `NEROSHOP_BUNDLE_TOR` defaults to `OFF`. Enabling it builds
an extra executable alongside the client and daemon. It does not link Tor into
either program. The standalone build uses the same recipe and needs neither
Qt nor Monero.

## Required inputs before a release

All four SHA-256 values are missing. The version choices below are build
candidates. Verify their availability and support status before packaging.
Use the exact release archives linked below. Check upstream signatures
against independently trusted release keys, then record each authenticated
archive's SHA-256 as 64 lowercase hex digits. The recipe never derives its
expected digest from a download.

| Release archive | Required environment or repository variable | Where to check the release |
| --- | --- | --- |
| [OpenSSL 3.5.5](https://github.com/openssl/openssl/releases/download/openssl-3.5.5/openssl-3.5.5.tar.gz) | `OPENSSL_SHA256` | [OpenSSL releases and checksums](https://openssl-library.org/source/) |
| [libevent 2.1.12-stable](https://github.com/libevent/libevent/releases/download/release-2.1.12-stable/libevent-2.1.12-stable.tar.gz) | `LIBEVENT_SHA256` | [Release assets and signature](https://github.com/libevent/libevent/releases/tag/release-2.1.12-stable) |
| [zlib 1.3.2](https://zlib.net/fossils/zlib-1.3.2.tar.gz) | `ZLIB_SHA256` | [zlib releases](https://zlib.net/) |
| [Tor 0.4.9.7](https://archive.torproject.org/tor-package-archive/tor-0.4.9.7.tar.gz) | `TOR_SHA256` | [Tor archives and signatures](https://archive.torproject.org/tor-package-archive/) |

In GitHub Actions, set the four repository variables and run **Linux x86-64
Tor bundle** manually. It configures the standalone project, runs the offline
tests, builds from source and archives the `bin/tor` directory, preserving
the execute bit and shipping the licenses and source digests. Missing or
malformed values stop configuration. The script verifies all four downloads
before extraction and rejects binaries with an ELF interpreter or dynamic
dependencies. Neither the test nor the packaging job starts a Tor daemon.

## Local build

Use a native Linux x86-64 host with Bash, CMake 3.16+, musl-gcc, GNU Make,
binutils, Perl, pkg-config, curl, CA certificates, tar, gzip and coreutils.
Export the four values before CMake configuration. The bundle also carries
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
