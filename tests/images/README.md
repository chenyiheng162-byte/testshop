# Image tests

Use Python 3, a C++17 compiler, OpenSSL, SQLite and the repository's fmt and
JSON headers. Run these commands from the repository root on a POSIX host.
Set `CPPFLAGS` and `LDFLAGS` for nonstandard OpenSSL paths if needed.

```sh
c++ -std=c++17 -pthread -DFMT_HEADER_ONLY -Isrc -isystem external/fmt/include \
  $CPPFLAGS tests/image_protocol.cpp src/core/protocol/p2p/image_protocol.cpp \
  src/core/crypto/sha3.cpp $LDFLAGS -lcrypto -o ./image-protocol-test
./image-protocol-test
python3 -B tests/image_stream_test.py
python3 -B tests/image_service_test.py
```

The SAM fixtures use temporary directories, synthetic keys and Unix socket
pairs. Set `SAM_TEST_TCP=1` to run against a fake bridge on an ephemeral TCP
loopback port. They never require a router. The service test passes a
two-piece binary fixture between the real publisher and downloader through
the bridge, then checks persistence across a restart, a delayed handshake and
a missing publication. Image decoding is exercised separately in Qt.

For the Qt tests install Qt 5.15 with Qt Quick 2.12, the offscreen platform
and PNG and JPEG support. No wallet build is needed.

```sh
cmake -S tests/images -B build-images -DIMAGE_TEST_QT=ON
cmake --build build-images
(cd build-images && ctest --output-on-failure)
```

On a live test network, run two GUI instances on separate profiles and routers
with `--i2p-images`. Publish an avatar and two product photos sharing a basename.
Check that the second GUI displays distinct gallery images and the avatar.
Stop the first GUI and restart the second to clear its cache. Verify local
fallbacks and absence of HTTP requests on misses. Restart the publisher using
its original profile and reopen the views. Check that legacy records and
non-PNG/JPEG local files still render without a STREAM request.
