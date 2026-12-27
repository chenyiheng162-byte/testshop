#!/bin/bash
# Real neroshopd and the real GUI on loopback. Every run gets its own network and process namespace:
# nothing can leave the machine, and nothing (daemon, tor) survives into the next run.
# usage: bash run.sh <dir with base/ and new/ builds> <out dir>
set -u
BINS=$1; O=$2; T=$(dirname "$(readlink -f "$0")")
for delay in ${DELAYS:-0 100}; do
  for rep in $(seq ${REPS:-3}); do
    for kind in base new; do
      tag=$kind-delay$delay-r$rep
      sudo timeout -k 10 600 unshare --net --pid --fork --mount-proc bash -c \
        "ip link set lo up; exec sudo -u $USER HOME=$HOME bash $T/one.sh $BINS $O $kind $delay $tag"
      echo "$tag finished $(date -u +%T)"
      grep -ha '^BENCH\|TypeError\|terminate called' $O/$tag-*.log | cut -c1-300 | sed "s/^/$tag /"
    done
  done
done
