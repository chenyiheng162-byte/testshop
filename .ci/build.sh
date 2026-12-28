#!/bin/bash
# Remote only (root, throw-away runner). Builds the GUI and daemon of the baseline and the new commits.
set -eu
S=/tmp/src; O=/tmp/buildlog; J=$(nproc); mkdir -p $O; export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null 2>&1
apt-get install -yq build-essential cmake git ccache curl libcurl4-openssl-dev pkg-config libssl-dev libzmq3-dev libunbound-dev libsodium-dev libunwind8-dev liblzma-dev libreadline-dev libexpat1-dev libpgm-dev libhidapi-dev libusb-1.0-0-dev libprotobuf-dev protobuf-compiler libudev-dev libboost-{chrono,date-time,filesystem,locale,program-options,regex,serialization,system,thread}-dev python3 bison flex qtbase5-dev qtdeclarative5-dev qttools5-dev qttools5-dev-tools > $O/apt.log 2>&1
git config --global --add safe.directory '*'
cp -a "$GITHUB_WORKSPACE" $S
cd $S; git checkout -qf 237d63f8
git submodule update --init --recursive --depth 1 external/monero-cpp > $O/sub.log 2>&1 || git submodule update --init --recursive external/monero-cpp >> $O/sub.log 2>&1
export PATH=/usr/lib/ccache:$PATH CCACHE_DIR=/tmp/ccache CCACHE_MAXSIZE=2G
M=external/monero-cpp/external/monero-project
(cd $M && cmake -S . -B build/release -DSTATIC=ON -DARCH=x86-64 -DBUILD_64=ON -DCMAKE_BUILD_TYPE=Release -DUSE_DEVICE_TREZOR=OFF && cmake --build build/release -j$J --target wallet cryptonote_protocol) > $O/monero.log 2>&1 || { grep -m20 -B2 -A4 'error' $O/monero.log; tail -20 $O/monero.log; exit 1; }
echo monero done
(cd external && cmake . -DCMAKE_BUILD_TYPE=Release && (make -j$J || make)) > $O/external.log 2>&1 || { tail -30 $O/external.log; exit 1; }
echo external done
for v in base=15894eed before=98bc8053 after=237d63f8; do
  n=${v%%=*}; git checkout -qf -- src; git checkout -qf ${v#*=}; git rev-parse HEAD | tee $O/sha-$n.txt
  python3 "$GITHUB_WORKSPACE/.ci/patch.py"
  mkdir -p build; (cd build && cmake .. -DCMAKE_BUILD_TYPE=Release && make -j$J neroshopd neroshop) > $O/build-$n.log 2>&1 || { grep -m30 -A4 'error' $O/build-$n.log; tail -20 $O/build-$n.log; exit 1; }
  A=/content/apps/$n; mkdir -p $A/pb; protoc -Iproto --python_out=$A/pb proto/message.proto
  for b in neroshopd neroshop; do cp "$(find build -name $b -type f -perm -u+x | head -1)" $A/; done
  for l in $(ldd $A/neroshop $A/neroshopd | awk '/=> \/tmp\/src/{print $3}' | sort -u); do cp $l $A/; done
  cp $O/sha-$n.txt $A/
  echo built $n
done
cp -r /content/apps/after/pb /content/apps/pb
curl -fsSL --retry 3 -o /tmp/monero.tar.bz2 https://downloads.getmonero.org/cli/monero-linux-x64-v0.18.5.5.tar.bz2
echo "143522112e46ff2a878e96986302da732fa51a34411e4a3a75e75c3775f82978  /tmp/monero.tar.bz2" | sha256sum -c
mkdir /tmp/mr && tar xjf /tmp/monero.tar.bz2 -C /tmp/mr --strip-components=1
cp /tmp/mr/monerod /tmp/mr/monero-wallet-rpc /content/apps/
