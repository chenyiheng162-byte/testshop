# Image delivery over I2P (version 1)

Run the POSIX GUI with `--i2p-images` to enable transfers. The default remains
local-only. The GUI uses SAM v3 STREAM over TCP to 127.0.0.1:7656, independently
of the daemon's DHT transport and the HTTP proxy setting. Neither peer lookup
nor transfer uses public DNS, HTTP or a direct TCP connection to the peer.

## Publish and discover

The subscriber uses a transient I2P destination for the life of the GUI.
Publishers can correlate requests in that session. The serving destination
persists separately in `keys/image-stream.key` under the app config directory.
It links publications across sessions and accounts on the same installation.
Submission shares the **original bytes**, including any EXIF location data.
Remove sensitive metadata before selecting files.

When serving is ready, submitting a PNG or JPEG stores the bytes by digest
in `datastore/shared-images.sqlite3`. Only these local publications can be
served. Previews and downloads never populate the table. A submission can
outlive a failed DHT put or a delisting. Anyone knowing the digest and host
can request it while the GUI is serving. To stop sharing, omit the switch.
To forget all publications, close the GUI and remove the sharing database.
This cannot recall copies on other peers.

Keep the existing `name`, `size`, `pieces` and `piece_size` in each listing
image or avatar. New files use a content hash plus an extension as their name
to disambiguate files sharing a basename. Add an optional field per image.

```json
"stream": {"v": 1, "host": "<52 lowercase base32 characters>.b32.i2p", "sha3": "<64 lowercase hex characters>"}
```

Old readers ignore the extension. New readers keep local display for legacy
records, unsupported formats and malformed or unknown extensions. A missing
router, pending startup or failed local store at submission leaves a local-only
record. Restart the GUI to reconnect a lost session. The DHT carries no image
bytes, private destinations or local paths. Hashes check bytes against the
record. They cannot authenticate the seller or guarantee honest content.

## One request per stream

After SAM negotiation send four ASCII bytes `NSI1` and the 64 ASCII hex digits
of the full-file SHA3-256 digest. Read a four-byte unsigned big-endian size.
Zero means unavailable. Require the exact advertised length, between 1 and
2,097,152 bytes inclusive (the existing NeroShop 2 MB limit). Read consecutive
512 KiB pieces, shortening only the last. Check each SHA3-256 against the
ordered `pieces` array of one to four lowercase hex digests, then check the
full digest. Close and discard partial data on timeout, EOF, bad framing or
mismatch. One stream retrieves one file without resumption or swarming.

## Display and cache

Provider workers try verified local data first. Only PNG and JPEG may arrive
over a stream. Require positive header dimensions fitting one of 1600×1600,
1920×1280 or 1280×1920 before decoding and the same dimensions afterward.
Cache decoded images by digest in memory, up to 24 MiB per provider. The GUI
keeps at most 4096 remote descriptors. An unavailable or invalid image falls
back to a local cover thumbnail or a bundled placeholder. No third-party
fetch follows an image failure. Reopening the view can retry an uncached miss.
