#!/usr/bin/env bash
# Run from the repository root. Pass --prepare DIR for the real Monero build.
set -euo pipefail
source_file=src/core/protocol/p2p/node.cpp
base=${BASE:-92b5dc320f8b5e20074ae71f532dd889eb49907b}
if [[ ${1:-} == --prepare ]]; then
    out=$2
    mkdir -p "$out"
else
    out=$(mktemp -d ./verify.XXXXXXXX)
    trap 'rm -rf "$out"' EXIT
fi

# Compile both method bodies without starting a node. Count only verifier wallets.
extract() {
    sed -nE '/^bool Node::verify\(/,/^\/\/---/ {
        s/(monero::)?monero_wallet_full::create_wallet/counted_create/g
        p
    }'
}
git show "$base:$source_file" | extract > "$out/before.inc"
extract < "$source_file" > "$out/after.inc"
if [[ ${1:-} != --prepare ]]; then
    "${CXX:-c++}" -std=c++17 -pthread -Iexternal/json/single_include -I"$out" tests/verify/verify.cpp -o "$out/test"
    "$out/test"
    "$out/test" --fail-first
fi
