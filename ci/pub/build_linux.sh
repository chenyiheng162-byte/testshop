#!/bin/bash
# Throw-away runner only (root). Builds the GUI, the daemon and the click driver into /tmp/apps.
set -eu
S=$GITHUB_WORKSPACE O=/tmp/buildlog J=$(nproc); mkdir -p $O /tmp/apps; export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null 2>&1
apt-get install -yq build-essential cmake git ccache curl libcurl4-openssl-dev pkg-config libssl-dev libzmq3-dev libunbound-dev libsodium-dev libunwind8-dev liblzma-dev libreadline-dev libexpat1-dev libpgm-dev libhidapi-dev libusb-1.0-0-dev libprotobuf-dev protobuf-compiler libudev-dev libboost-{chrono,date-time,filesystem,locale,program-options,regex,serialization,system,thread}-dev python3 bison flex qtbase5-dev qtdeclarative5-dev qttools5-dev qttools5-dev-tools > $O/apt.log 2>&1
git config --global --add safe.directory '*'
cd $S; { git submodule update --init external/monero-cpp && git -C external/monero-cpp submodule update --init external/monero-project && git -C external/monero-cpp/external/monero-project submodule update --init --recursive; } > $O/sub.log 2>&1 || { tail -20 $O/sub.log; exit 1; }
export PATH=/usr/lib/ccache:$PATH CCACHE_DIR=/tmp/ccache CCACHE_MAXSIZE=2G
M=external/monero-cpp/external/monero-project
(cd $M && cmake -S . -B build/release -DSTATIC=ON -DARCH=x86-64 -DBUILD_64=ON -DCMAKE_BUILD_TYPE=Release -DUSE_DEVICE_TREZOR=OFF && cmake --build build/release -j$J --target wallet cryptonote_protocol) > $O/monero.log 2>&1 || { grep -m20 -B2 -A4 'error' $O/monero.log; tail -20 $O/monero.log; exit 1; }
echo monero done
(cd external && cmake . -DCMAKE_BUILD_TYPE=Release && (make -j$J || make)) > $O/external.log 2>&1 || { tail -30 $O/external.log; exit 1; }
echo external done
python3 ci/pub/regtest.py
mkdir -p build; (cd build && cmake .. -DCMAKE_BUILD_TYPE=Release && make -j$J neroshopd neroshop) > $O/build.log 2>&1 || { grep -m30 -A4 'error' $O/build.log; tail -20 $O/build.log; exit 1; }
A=/tmp/apps; mkdir -p $A/pb; protoc -Iproto --python_out=$A/pb proto/message.proto
for b in neroshopd neroshop; do cp "$(find build -name $b -type f -perm -u+x | head -1)" $A/; done
for l in $(ldd $A/neroshop $A/neroshopd | awk -v s="$S/" 'index($3, s) == 1 {print $3}' | sort -u); do cp $l $A/; done
g++ -std=c++17 -O2 -shared -fPIC -DQT_GUI_LIB -DQT_WIDGETS_LIB ci/pub/driver.cpp -o $A/driver.so $(pkg-config --cflags --libs Qt5Quick Qt5Qml Qt5Widgets Qt5Network Qt5Test) -ldl
curl -fsSL --retry 3 -o /tmp/monero.tar.bz2 https://downloads.getmonero.org/cli/monero-linux-x64-v0.18.5.5.tar.bz2
echo "143522112e46ff2a878e96986302da732fa51a34411e4a3a75e75c3775f82978  /tmp/monero.tar.bz2" | sha256sum -c
mkdir /tmp/mr && tar xjf /tmp/monero.tar.bz2 -C /tmp/mr --strip-components=1
cp /tmp/mr/monerod /tmp/mr/monero-wallet-rpc $A/
