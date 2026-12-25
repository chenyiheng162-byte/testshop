#!/bin/bash
# issue 330's literal compile command on an old and a newer glibc, with a fake SAM bridge
export DEBIAN_FRONTEND=noninteractive; apt-get update -qq >/dev/null; apt-get install -yqq g++ libssl-dev python3 >/dev/null 2>&1
ldd --version | head -1; cd /tmp; cp /w/src-fix/src/core/network/sam_client.* /w/issue/main2.cpp .
python3 /w/lab-glibc/fake_sam.py > /tmp/sam.log 2>&1 &
sleep 1
for f in "" "-pthread"; do rm -f i2p.key; g++ -std=c++17 sam_client.cpp main2.cpp -lcrypto -lssl $f -o sam_client2 || { echo "link failed with '$f'"; continue; }
  timeout 8 ./sam_client2 > out 2>&1; rc=$?; echo "flags '$f': exit $rc (124 = still running after 8 s)"; grep -a -A2 terminate out; done
