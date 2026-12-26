#!/usr/bin/env bash
# Install the package in a clean ubuntu:22.04 container, start both programs and
# remove it again. Needs Docker. The programs run with --network none, so nothing
# reaches the Tor network or other nodes.
set -euo pipefail
[[ $# == 2 ]] || { echo "Usage: $0 package.deb output-dir" >&2; exit 1; }
deb=$(realpath "$1")
mkdir -p "$2"
out=$(realpath "$2")
chmod 0777 "$out"
here=$(cd "$(dirname "$0")" && pwd)
tag=neroshop-test-$$
trap 'docker rm -f "$tag" >/dev/null 2>&1; docker rmi -f "$tag:installed" "$tag:tools" >/dev/null 2>&1 || true' EXIT

echo '== install (apt, no recommended packages)'
docker run --name "$tag" -v "$deb:/tmp/neroshop.deb:ro" -e DEBIAN_FRONTEND=noninteractive ubuntu:22.04 bash -euc '
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends /tmp/neroshop.deb >/dev/null
    useradd -m tester
    dpkg -L neroshop > /neroshop.files
    for program in /usr/lib/neroshop/neroshop /usr/lib/neroshop/neroshopd; do
        if ldd "$program" | grep "not found"; then exit 1; fi
    done
    tor --version | head -n1
    du -sh /usr/lib/neroshop
' | tee "$out/install.log"
docker commit "$tag" "$tag:installed" >/dev/null
docker rm "$tag" >/dev/null

echo '== start neroshopd and the client (offscreen, only what the package pulled in)'
failed=0
docker run --rm --network none -v "$here:/test:ro" -v "$out:/out" -u tester -e HOME=/home/tester -e USER=tester \
    "$tag:installed" bash /test/run-programs.sh offscreen || failed=1

echo '== screenshots (Xvfb, test tools added on top of the installed image)'
docker run --name "$tag" -e DEBIAN_FRONTEND=noninteractive "$tag:installed" bash -euc '
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends xvfb xauth xdotool imagemagick libgl1-mesa-dri gdb >/dev/null'
docker commit "$tag" "$tag:tools" >/dev/null
docker rm "$tag" >/dev/null
docker run --rm --network none -v "$here:/test:ro" -v "$out:/out" -u tester -e HOME=/home/tester -e USER=tester \
    "$tag:tools" bash /test/run-programs.sh xvfb || failed=1

echo '== diagnostic: offscreen again, with a debugger at hand'
docker run --rm --network none -v "$here:/test:ro" -v "$out:/out" -u tester -e HOME=/home/tester -e USER=tester \
    "$tag:tools" bash /test/run-programs.sh offscreen || failed=1

echo '== remove'
docker run --rm -e DEBIAN_FRONTEND=noninteractive "$tag:installed" bash -euc '
    apt-get purge -y -qq neroshop >/dev/null
    apt-get autoremove --purge -y -qq >/dev/null
    left=0
    while read -r path; do
        # Directories that other packages also own are expected to stay.
        if [[ -f $path || -L $path ]] || [[ $path == *neroshop* && -e $path ]]; then
            echo "left behind: $path"; left=1
        fi
    done < /neroshop.files
    if dpkg -s neroshop >/dev/null 2>&1; then echo "dpkg still lists neroshop"; left=1; fi
    for name in neroshop neroshopd; do
        if command -v "$name"; then echo "$name still on PATH"; left=1; fi
    done
    [[ $left == 0 ]] && echo "removed cleanly"
' | tee "$out/remove.log"
[[ $failed == 0 ]] || { echo "FAIL: a start test failed, see above"; exit 1; }
