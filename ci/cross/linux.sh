#!/usr/bin/env bash
# One private network and PID namespace per application. Only share the mailbox.
set -euo pipefail
case_name=$1
root=$PWD/lab
mkdir "$root/bus"
chmod 777 "$root/bus" "$root/evidence"
run_guest() {
    local side=$1
    docker run --rm --init --network none --cap-drop ALL --security-opt no-new-privileges \
        --memory 2700m --memory-swap 2700m --pids-limit 512 --shm-size 256m \
        -v "$root/$side:/lab/$side:ro" -v "$root/driver-$side:/lab/driver-$side:ro" \
        -v "$root/evidence:/lab/evidence" -v "$root/bus:/lab/bus" \
        "cross-$side" "$case_name" "$side" /lab
}
if [[ $case_name == wine-* ]]; then
    run_guest windows &
    other=$!
    result=0
    run_guest linux || result=1
    wait "$other" || result=1
    exit "$result"
fi
run_guest linux
