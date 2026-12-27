# Product photos over the existing daemon connection

**Decision for #144 on main-new (61d9a15).** Start with listing photos over Tor.
The GUI launches the daemon without a network flag. Its default is Tor, and
`Node::send_query` already reuses framed TCP connections. Leave avatar delivery
and I2P transport for a separate decision.

| Option | Trade-off |
| --- | --- |
| Separate I2P SAM STREAM service | Fits the original issue and can use a separate downloader identity. Requires an I2P router, new destination keys, discovery and a second service lifecycle. The current SAM client uses datagrams. |
| Ordinary DHT GET/PUT per chunk | Replicas could outlive an offline seller. PUT validates typed records and listings use provider announcements. Storing blobs would change validation, replication, quotas and expiry. |
| **Read-only pull from listing providers** | One new method on the existing connection. No image PUT, new listener, published endpoint, schema change or protobuf regeneration. A cold miss needs an online provider. |

## How a photo reaches the screen

1. A worker checks one file snapshot, prepares a preview and supplies the existing
   `size`, `piece_size` and SHA3-256 `pieces`. Save that snapshot under the
   listing key using a content-derived filename. Older basename hashes still work.
2. On a local miss, a dedicated `ValueLoader` issues IPC GET for
   `image:<listing key>:<size>:<piece size>:<hash>[:<hash>…]`. The daemon tries
   announced providers, then discovery. It asks up to four distinct onion
   services using `get_image` with `id`, `key` and byte `offset`. Replies use
   the same socket and existing string map, at most 96 KiB per block before base64.
3. A peer can only read a matching cached publication. The server selects a
   local hash-shaped filename and rejects symlinks. Neither side accepts a
   request path. The buyer writes nothing to disk. It checks exact lengths,
   every piece hash and the image header before Qt decodes a PNG or JPEG.
   Limit each file to 2 MiB and positive dimensions fitting 1600×1600,
   1920×1280 or 1280×1920. Reject incomplete replies and failed decodes.
4. Concurrent viewers share work and a 24 MiB memory cache. An offline or
   outdated peer can time out. Show the local cover or placeholder and retry
   on a later visit. Older readers keep local display. Records without hashes
   stay local.

## Privacy and trust

No IP address or new seller destination is published. Existing Tor frames
identify each daemon by onion address and port. Providers can link automatic
requests to a buyer's onion and listing. Discovery peers see the lookup.
Anyone with the listing can request the published original, including EXIF.
The listing signature covers its ID. Hashes check consistency with the
observed metadata and cannot authenticate that metadata.

**AI disclosure** — I used Codex to compare the designs and prepare this note.
