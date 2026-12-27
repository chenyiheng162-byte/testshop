# Two-daemon image check on Ubuntu 22.04

Use a Linux host with unprivileged user and network namespaces enabled. Have
these Ubuntu packages installed before the run.

* g++, libssl-dev, libsqlite3-dev, libboost-dev
* protobuf-compiler, libprotobuf-dev, python3-protobuf
* iproute2, util-linux

Run the following from the checkout as an ordinary user.

    ./cloud/run.sh

There is no download step. The script creates a fresh network namespace
with only loopback, plus a PID namespace for cleanup. If isolation fails,
stop there. The script builds from source once, then allows two minutes
for the checks.

One private seed introduces a seller and a buyer. Each runs the daemon
entry point with its own SQLite database. A SOCKS5 relay accepts only the
three test names and forwards frames to fixed ports on 127.0.0.1. There is
no DNS lookup or overlay router. The test build uses a temporary source
copy with private bootstrap settings, separate ports and directories, and
synthetic onion names in place of Tor startup. Calls requiring a wallet
signature always fail in this build.

The seller starts with one listing already in its cache. The test waits for
its normal provider announcement. It checks the local IPC result, a buyer
cache miss and rejection above 2 MiB before transfer. The relay renames
one method to exercise an old peer's unknown-method reply, flips a byte in
another transfer and drops a connection during the second chunk. Each
attempt must return no bytes. After an offline miss and seller restart, the
buyer must get the original PNG twice, with all 20 offsets observed each time.
The script exits nonzero on failure. Running the same harness against
the original daemon should fail at the seller's first image lookup.

This covers daemon IPC, discovery and TCP image transfer. Signed listing
publication, a real Tor circuit and Qt rendering need separate checks.

AI disclosure: I used an AI assistant to write this test.
