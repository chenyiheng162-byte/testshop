#!/bin/bash
# build and run with TSan, then ASan
set -e
cd "$(dirname "$0")"
for s in thread address; do python3 build.py ../repo "$1/w-$s" --sanitize=$s; echo "== $s"; "$1/w-$s/test"; done
