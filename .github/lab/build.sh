set -euo pipefail
mkdir -p build/pb window-bin
cpu=default
monero=external/monero-cpp/external/monero-project
# Use the original Monero source. Batch sizes are requested by the fault proxy.
grep -nE 'm_is_synced|is_daemon_synced\(' external/monero-cpp/src/wallet/monero_wallet_full.cpp
grep -n -C3 'max_block_count' "$monero/src/rpc/core_rpc_server_commands_defs.h"
cmake -S "$monero" -B "$monero/build/release" -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" \
    -DARCH="$cpu" -DBUILD_SHARED_LIBS=OFF -DSTATIC=OFF -DBUILD_TESTS=OFF \
    -DMANUAL_SUBMODULES=ON -DSTACK_TRACE=OFF
cmake --build "$monero/build/release" --target wallet cryptonote_protocol rpc_base \
    net lmdb easylogging hardforks device_trezor multisig version randomx blocks checkpoints daemon
cp "$monero/build/release/bin/monerod" window-bin/
protoc --proto_path=proto --cpp_out=build/pb proto/message.proto
cmake -S external -B cmake-build-external -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DCMAKE_CXX_STANDARD=17
cmake --build cmake-build-external --target monero-cpp qrcodegen sqlite3 lua fmt
for pair in fixed:76ef5798715961955dc5f15a6d931b56b3d46aed prior:017974ff6d98a6ec0747a0393da8ae19b854d0cd stack:369ceb0d53199a1b9d31fbfa7fa7f70ddb4585d3; do
 name=${pair%:*}
 ref=${pair#*:}
 git log --format='%H %T' -1 "$ref"
 git restore --source="$ref" -- src qml qml.qrc CMakeLists.txt proto
 python3 .github/lab/prepare.py
 protoc --proto_path=proto --cpp_out=build/pb proto/message.proto
 cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG"
 cmake --build build --target neroshop neroshopd
 mkdir -p window-bin/"$name"
 cp build/neroshop{,d} window-bin/"$name"/
done
