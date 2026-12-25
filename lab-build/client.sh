#!/bin/bash
# Runs in a clean container: the exact compile commands from #330, then both regression suites.
set -e
. /etc/os-release
case "$ID" in
  ubuntu|debian) export DEBIAN_FRONTEND=noninteractive; apt-get update -q >/dev/null 2>&1; apt-get install -yq g++ libssl-dev python3 >/tmp/pkg.log 2>&1 || { tail -20 /tmp/pkg.log; exit 1; } ;;
  arch) pacman -Syu --noconfirm --needed gcc openssl python >/tmp/pkg.log 2>&1 || { tail -20 /tmp/pkg.log; exit 1; } ;;
  fedora) dnf install -yq gcc-c++ openssl-devel python3 >/tmp/pkg.log 2>&1 || { tail -20 /tmp/pkg.log; exit 1; } ;;
esac
echo "== $PRETTY_NAME $(uname -m), $(g++ --version | head -1), $(openssl version 2>/dev/null || echo no openssl binary)"
mkdir /t; cp -r /w/src-new /t/src; cd /t/src/src/core/network
cp /w/issue/main.cpp /w/issue/main2.cpp .
g++ sam_client.cpp main.cpp -lcrypto -lssl -o sam_client
g++ sam_client.cpp main2.cpp -lcrypto -lssl -o sam_client2
echo "PASS commands from the issue, without -pthread"
cd /t/src
CXXFLAGS="-Wall -Wextra" python3 tests/sam_control_regression.py
python3 tests/sam_client_regression.py
