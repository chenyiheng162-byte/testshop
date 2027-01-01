# Offline photo checks

From the repository root, use a C++17 compiler, Python 3.9+, OpenSSL with
SHA3 and Ed25519, zlib development headers and Node.js 18+. On macOS set
`OPENSSL_PREFIX` to the local OpenSSL installation prefix.

    nice -n 15 node tests/images/publish.cjs
    nice -n 15 node tests/images/listing_image.cjs --negative
    nice -n 15 python3 -I -B tests/images/card_queue.py --negative
    nice -n 15 python3 -I -B tests/images/check.py --negative

The signing test uses the production image records, Serializer::sign and
get_signed_text. An Ed25519 test wallet signs the same JSON that the app
passes to Monero. Both listing shapes must verify. Adding, removing or
changing the preview without signing again must fail. The stock update
checks cover both listing formats and guard against doing image work on Save.

The RPC check serves a published JPEG preview through get_image. It checks
the 32 KiB limit, dimensions, digest-based name, thumbnail and gallery
separation, and rejection of symlinks and non-JPEG replies. A busy peer
gets two short retries. A missing preview is distinct from a transport failure.

The Node card checks evaluate the QML bindings, including scrolling out of
range and showing the placeholder. The worker check holds three downloads
open, promotes the last of 20 covers and cancels the rest. It also opens
a page while the cancelled card connection is closing. Negative controls
remove the viewport boundary, placeholder, offline fallback, local hit,
promotion, transient reply handling, requeueing on a fresh connection and shutdown.
The Qt test also checks local files and cancellation in a Flickable.

The transfer runner checks metadata and file boundaries, provider selection
and actual binary transfers over Unix socket pairs. The last test calls
the production RPC dispatch on both ends. It substitutes the provider
table, listing database and socket framing. The queue case charges base64
bytes at 20 KiB/s on a fake clock. Four workers must deliver six different
2 MiB PNGs on the first attempt. The screen case runs both handlers for 20
different 2 MiB legacy covers from one seller at the same simulated rate. This
counts base64 payload only, without framing, round trips or discovery.

The six-photo page timeout is 1,125 s. A screen of 20 covers adds 14 more
transfers at 180 s each, for 3,645 s total. The IPC timeout stays at 755 s.

The Tor reader test pauses workers and checks that orders get through
during a 600-message burst, with partial frames on several connections,
while a large frame is being processed and while slow buyers fill the
upload queue. Other cases cover cancellation, sharing a download,
independent sellers and releasing slots after errors.
See [the Qt checks](qt/README.md) for the delegate and provider.

The negative run must first pass the unmodified suite. Seven changes to
temporary copies then exercise the assertions below. A compile error or
timeout fails the runner.

| Case | Expected failure when a guard or behavior is removed |
| --- | --- |
| busy preview | Giving up on the first busy reply loses a valid preview. |
| queue | Counting queue time against the transfer loses later photos. |
| large | Returning only block zero loses the rest of a 2 MiB PNG. |
| corrupt | Skipping the buyer's hash check accepts a changed second block. |
| disconnect | Retrying a short read makes a third request on a dead stream. |
| offline | Retrying the same provider violates the attempt limit. Returning only block zero also breaks recovery. |
| repeat | Keeping the previous assembly skips the second transfer. |
| legacy | Retrying an empty result repeats the unsupported request. |

An old peer is represented here by a missing value.
