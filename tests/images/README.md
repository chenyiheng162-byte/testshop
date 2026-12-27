# Offline photo checks

From the repository root, use a C++17 compiler, Python 3.9+, OpenSSL with
SHA3, zlib development headers and Node.js 18+. On macOS set
`OPENSSL_PREFIX` to the local OpenSSL installation prefix.

    nice -n 15 node tests/images/publish.cjs
    nice -n 15 python3 -I -B tests/images/check.py --negative

The Python runner checks metadata and file boundaries, provider selection
and actual binary transfers over Unix socket pairs. The last test calls
the production RPC dispatch on both ends. It substitutes the provider
table, listing database and socket framing. Run [the Ubuntu check](../../cloud/README.md)
for daemon processes, protobuf and private loopback TCP.

The negative run must first pass the unmodified suite. Five changes to
temporary copies then exercise the assertions below. A compile error or
timeout fails the runner.

| Case | Expected failure when a guard or behavior is removed |
| --- | --- |
| large | Returning only block zero loses the rest of a 2 MiB PNG. |
| corrupt | Skipping the buyer's hash check accepts a changed second block. |
| disconnect | Retrying a short read makes a third request on a dead stream. |
| offline | Retrying the same provider violates the attempt limit. Returning only block zero also breaks recovery. |
| repeat | Keeping the previous assembly skips the second transfer. |
| legacy | Retrying an empty result repeats the unsupported request. |

An old peer is represented here by a missing value. The Ubuntu relay also
renames the method to exercise an actual unknown-method response.
