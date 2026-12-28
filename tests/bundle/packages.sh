#!/usr/bin/env bash
# Bound update and install together, even when the mirror stalls.
set -eu
for attempt in 1 2 3 4; do
  echo "System dependencies, attempt $attempt of 4"
  if sudo timeout -k 5s 175s bash -ec '
    export DEBIAN_FRONTEND=noninteractive
    apt-get -o APT::Update::Error-Mode=any update -q
    apt-get install -yq "$@"
  ' install "$@"; then
    exit 0
  fi
  if [ "$attempt" != 4 ]; then sleep 5; fi
done
exit 1
