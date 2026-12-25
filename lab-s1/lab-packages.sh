#!/bin/bash
# README step 2 (plus the build tools a bare container lacks)
set -e
. /etc/os-release
if [ "$ID" = arch ]; then
  pacman -Syu --noconfirm --needed base-devel cmake git curl bzip2 zstd qt5-declarative qt5-quickcontrols qt5-quickcontrols2 qt5-graphicaleffects \
    tor boost openssl zeromq libpgm unbound libsodium libunwind xz readline expat gtest python ccache qt5-tools hidapi libusb protobuf systemd > /tmp/pkg.log 2>&1 || { tail -30 /tmp/pkg.log; exit 1; }
else
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q > /tmp/pkg.log 2>&1
  apt-get install -yq git ca-certificates curl bzip2 xz-utils zstd build-essential cmake ccache python3 bison flex pkg-config \
    libcurl4-openssl-dev qtdeclarative5-dev qml-module-qt-labs-platform qml-module-qtquick-controls qml-module-qtquick-controls2 \
    qml-module-qtquick-shapes qml-module-qtquick-dialogs libssl-dev libzmq3-dev libunbound-dev libsodium-dev libunwind-dev \
    liblzma-dev libreadline-dev libexpat1-dev libpgm-dev qttools5-dev-tools libhidapi-dev libusb-1.0-0-dev libudev-dev \
    libboost-all-dev libprotobuf-dev protobuf-compiler python3-protobuf >> /tmp/pkg.log 2>&1 || { tail -30 /tmp/pkg.log; exit 1; }
fi
git config --global --add safe.directory '*'
echo "== $PRETTY_NAME $(uname -m), $(g++ --version | head -1), $(cmake --version | head -1), $(protoc --version), $(openssl version)"
