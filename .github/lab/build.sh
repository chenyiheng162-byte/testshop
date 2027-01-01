set -euo pipefail
mkdir -p build/pb window-bin
cpu=default
monero=external/monero-cpp/external/monero-project
# Limit replies to exercise genuine multi-batch refresh on a short chain.
grep -E 'BLOCKS.*(SYNCHRONIZING|SYNC)' "$monero/src/cryptonote_config.h"
sed -i -E '/^#define (BLOCKS_SYNCHRONIZING_DEFAULT_COUNT|BLOCKS_SYNCHRONIZING_MAX_COUNT|BLOCKS_IDS_SYNCHRONIZING_DEFAULT_COUNT) /s/[0-9]+/64/' "$monero/src/cryptonote_config.h"
grep -E 'BLOCKS.*(SYNCHRONIZING|SYNC)' "$monero/src/cryptonote_config.h"
cmake -S "$monero" -B "$monero/build/release" -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" \
    -DARCH="$cpu" -DBUILD_SHARED_LIBS=OFF -DSTATIC=OFF -DBUILD_TESTS=OFF \
    -DMANUAL_SUBMODULES=ON -DSTACK_TRACE=OFF
cmake --build "$monero/build/release" --target wallet cryptonote_protocol rpc_base \
    net lmdb easylogging hardforks device_trezor multisig version randomx blocks checkpoints daemon
cp "$monero/build/release/bin/monerod" window-bin/
protoc --proto_path=proto --cpp_out=build/pb proto/message.proto
cmake -S external -B cmake-build-external -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DCMAKE_CXX_STANDARD=17
cmake --build cmake-build-external --target monero-cpp qrcodegen sqlite3 lua fmt
for pair in fixed:ac1b3dcc old:58077f94 stack:21462164; do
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
