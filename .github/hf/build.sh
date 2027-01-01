set -euo pipefail
mkdir -p build/pb window-bin/{home,catalog}
cpu=default
sed -i -E 's/[a-z2-7]{56}\.onion/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.onion/g;s/[a-z2-7]{52}\.b32\.i2p/localhost/g' src/neroshop_config.hpp
monero=external/monero-cpp/external/monero-project
cmake -S "$monero" -B "$monero/build/release" -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" \
    -DARCH="$cpu" -DBUILD_SHARED_LIBS=OFF -DSTATIC=OFF -DBUILD_TESTS=OFF \
    -DMANUAL_SUBMODULES=ON -DSTACK_TRACE=OFF
cmake --build "$monero/build/release" --target wallet cryptonote_protocol rpc_base \
    net lmdb easylogging hardforks device_trezor multisig version randomx blocks checkpoints

# The external pb target declares its output in a different directory.
protoc --proto_path=proto --cpp_out=build/pb proto/message.proto
cmake -S external -B cmake-build-external -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DCMAKE_CXX_STANDARD=17
cmake --build cmake-build-external --target monero-cpp qrcodegen sqlite3 lua fmt
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG"
cmake --build build --target neroshop neroshopd


cp build/neroshop{,d} window-bin/catalog/
git restore --source=6f0f8305392a144c7104fc77d093c296f8549e30 -- src/gui qml qml.qrc tests
cmake --build build --target neroshop neroshopd
cp build/neroshop{,d} window-bin/home/
git diff --stat HEAD
