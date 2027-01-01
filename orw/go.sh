#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
H=$PWD
W="$H/.work"
S="$W/src"
M="$S/external/monero-cpp/external/monero-project"
APP="$W/app"
REV=c336bbba42b69d4972d50596f35cefe0176e8418
CLI=143522112e46ff2a878e96986302da732fa51a34411e4a3a75e75c3775f82978
export DEBIAN_FRONTEND=noninteractive CMAKE_BUILD_PARALLEL_LEVEL=2
if [[ ${1:-} != --timed ]]; then
    [[ $EUID == 0 && $(uname -sm) == 'Linux x86_64' ]] || { echo 'Requires Linux x86_64 and root'; exit 2; }
    mkdir -p out "$APP"
    exec 9>"$W/lock"
    flock -n 9 || { echo 'Another run is active'; exit 1; }
    exec timeout --kill-after=45s 169m bash "$H/go.sh" --timed "$@"
fi
shift
O=$(mktemp -d "$H/out/$(date -u +%Y%m%dT%H%M%SZ)-XXXX")
echo "Evidence $O"
printf '%s\n' "$REV" > "$O/revision"
export CCACHE_DIR="$W/ccache"
export PATH="/usr/lib/ccache:/usr/bin:/usr/sbin:$PATH"
deps() {
    apt-get -o Acquire::Retries=3 update -q
    apt-get -o Acquire::Retries=3 install -yq build-essential cmake git ccache curl libcurl4-openssl-dev pkg-config libssl-dev libzmq3-dev libunbound-dev libsodium-dev libunwind8-dev liblzma-dev libreadline-dev libexpat1-dev libpgm-dev libhidapi-dev libusb-1.0-0-dev libprotobuf-dev protobuf-compiler libudev-dev libboost-{chrono,date-time,filesystem,locale,program-options,regex,serialization,system,thread}-dev bison flex qtbase5-dev qtdeclarative5-dev qttools5-dev qttools5-dev-tools qtquickcontrols2-5-dev libqt5network5t64 libqt5concurrent5t64 libqt5test5t64 qt5-image-formats-plugins libqt5svg5 nlohmann-json3-dev \
  qml-module-qt-labs-platform qml-module-qtquick2 qml-module-qtquick-controls qml-module-qtquick-controls2 qml-module-qtquick-shapes qml-module-qtquick-dialogs qml-module-qtquick-layouts qml-module-qtquick-window2 qml-module-qtquick-templates2 qml-module-qtgraphicaleffects xvfb openbox imagemagick x11-utils libgl1-mesa-dri fonts-dejavu-core python3 libsqlite3-dev iproute2 util-linux procps passwd bzip2 ca-certificates zbar-tools
    pkg-config --modversion Qt5Widgets Qt5Quick Qt5Qml Qt5Network Qt5Concurrent Qt5Test
}
fetch() {
    if [[ ! -d $S/.git ]]; then
        git init -q "$S"
    fi
    cd "$S"
    if ! git cat-file -e "$REV^{commit}" 2>/dev/null; then
        git fetch --no-tags https://github.com/chenyiheng162-byte/testshop.git refs/heads/check/r416
        git merge-base --is-ancestor "$REV" FETCH_HEAD
    fi
    # The previous acceptance run may have patched the old checkout.
    local patched=(src/core/wallet/wallet.cpp src/core/protocol/p2p/node.cpp
        src/gui/user_manager.cpp src/core/network/tor_manager.cpp src/gui/proxy_manager.cpp
        src/neroshop_config.hpp src/core/settings.cpp src/gui/wallet_node_provider.cpp)
    if git rev-parse --verify HEAD >/dev/null 2>&1; then
        git restore --source=HEAD -- "${patched[@]}"
    fi
    git checkout -q --detach "$REV"
    [[ $(git rev-parse HEAD^) == ccc11e4679c03e4df1bb462f20fe6670a71f716c ]] || return 1
    git diff --quiet "$REV" -- qml qml.qrc
    [[ $(git rev-parse "$REV:external/monero-cpp") == 4cd4dbe929f9b16f0946df03e48e81bb986fb980 ]] || return 1
    [[ $(git rev-parse HEAD) == "$REV" ]] || return 1
    git submodule update --init --jobs 2 -- external/monero-cpp
    git -C external/monero-cpp submodule update --init -- external/monero-project
    git -C "$M" submodule update --init --recursive --jobs 2
    [[ $(git -C external/monero-cpp rev-parse HEAD) == "$(git rev-parse "$REV:external/monero-cpp")" ]] || return 1
    git -C "$M" rev-parse HEAD
    git -C external/monero-cpp rev-parse HEAD
    /usr/bin/python3 "$H/regtest.py"
    git diff -- src > "$O/regtest.diff"
    cd "$W"
    if ! echo "$CLI  cli.tar.bz2" | sha256sum -c --status; then
        curl -fsSL --retry 4 -o cli.tar.bz2 https://downloads.getmonero.org/cli/monero-linux-x64-v0.18.5.5.tar.bz2
    fi
    echo "$CLI  cli.tar.bz2" | sha256sum -c
    tar xjf cli.tar.bz2 --strip-components=1 -C "$APP" --wildcards '*/monerod' '*/monero-wallet-rpc'
}
monero() {
    cd "$M"
    cmake -S . -B build/release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG" -DSTATIC=ON -DARCH=x86-64 -DBUILD_64=ON -DCMAKE_BUILD_TYPE=Release -DUSE_DEVICE_TREZOR=OFF
    cmake --build build/release -j4 --target wallet cryptonote_protocol
}
external() {
    cd "$S/external"
    mkdir -p ../build/pb
    protoc -I ../proto --cpp_out=../build/pb ../proto/message.proto
    cmake . -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG"
    make -j4
}
build() {
    cd "$S"
    [[ $(git rev-parse HEAD) == "$REV" ]] || return 1
    git diff --quiet "$REV" -- qml qml.qrc
    grep -q 'wallet_config_obj.m_regtest = true' src/core/wallet/wallet.cpp
    cmake -S . -B build -DCMAKE_AUTOGEN_PARALLEL=1 -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -DNDEBUG"
    cmake --build build -j4 --target neroshopd neroshop
    install -m755 build/neroshop build/neroshopd "$APP/"
    printf '%s\n' "$REV" > "$APP/revision"
}
driver() {
    gcc -O2 -shared -fPIC portmap.c -ldl -o "$APP/portmap.so"
    g++ -std=c++17 -O1 -shared -fPIC driver.cpp -o "$APP/driver.so" \
        $(pkg-config --cflags --libs Qt5Widgets Qt5Quick Qt5Qml Qt5Network Qt5Test) -ldl
    install -m755 faketor "$APP/tor"
}
scenario() {
    [[ $(cat "$APP/revision") == "$REV" ]] || { echo 'Build revision mismatch'; return 1; }
    sha256sum "$APP"/{neroshop,neroshopd,driver.so,portmap.so,tor,monerod,monero-wallet-rpc} || return 1
    local limit=15m
    case "$1" in
        S) limit=38m ;;
        S-offline) limit=28m ;;
        S-escrow|B|C-*) limit=25m ;;
        A) limit=26m ;;
        M) limit=18m ;;
        E) limit=12m ;;
    esac
    timeout --foreground --kill-after=45s "$limit" /usr/bin/python3 -B -u "$H/flows.py" "$1" "$APP" "$O/$1"
}
stage() (
    set -e
    name=$1 start=$SECONDS
    echo "$(date -u +%T) start $name" | tee -a "$O/times.log"
    exec 3>&1
    trap 'exit 124' TERM
    trap 'rc=$?
          exec >&3 2>&1
          echo "$(date -u +%T) $name $((SECONDS-start))s rc=$rc" | tee -a "$O/times.log"
          if ((rc)) && [[ -f $O/$name.log ]]; then tail -35 "$O/$name.log"; fi' EXIT
    case "$name" in
        deps|fetch|monero|external|build|driver) "$name" >"$O/$name.log" 2>&1 ;;
        S|S-offline|S-escrow|A|M|E|B|C-refund|C-dispute|D) scenario "$name" >"$O/$name.log" 2>&1 ;;
        *) echo "Unknown stage $name"; exit 2 ;;
    esac
)
suite() {
    local s pid
    # Keep ephemeral connections off client ports even for a single scenario.
    echo 50880-56999 > /proc/sys/net/ipv4/ip_local_reserved_ports || echo "cannot reserve ports"
    for s in "$@"; do
        # Keep errexit inside stage and collect every independent result.
        stage "$s" & pid=$!
        if wait "$pid"; then
            continue
        else
            # Preserve an earlier failure even after later cases succeed.
            status=$?
            mkdir -p "$O/$s/shots"
            if [[ -f $O/$s/result.json ]]; then
                # A forced stop can leave an intact checkpoint without a final status.
                /usr/bin/python3 -B - "$O/$s/result.json" "$status" <<'PYFAIL' || echo "Invalid result for $s"
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
report = json.loads(path.read_text())
report.update(status="FAIL", exit_code=int(sys.argv[2]))
report.setdefault("error", "Scenario exited before completion. See scenario log.")
for step in report.get("results", {}).values():
    if step.get("status") == "running":
        step.update(status="FAIL", error=report["error"])
path.write_text(json.dumps(report, indent=1))
PYFAIL
            else
                printf '{"mode":"%s","status":"FAIL","steps":[],"results":{},"facts":{},"error":"Exit %s before first save. See %s.log"}\n' \
                    "$s" "$status" "$s" > "$O/$s/result.json"
            fi
        fi
    done
}
if [[ $# == 0 || $1 == all ]]; then
    # Colab has git and curl. On a minimal image install them first.
    if command -v git && command -v curl && command -v bzip2; then
        stage fetch & fetch_pid=$!
        stage deps & deps_pid=$!
        status=0
        wait "$deps_pid" || status=$?
        wait "$fetch_pid" || status=$?
        ((status == 0)) || exit "$status"
    else
        stage deps
        stage fetch
    fi
    set -- monero external build driver test
fi
status=0
for task in "$@"; do
    case "$task" in
        test) suite S S-offline S-escrow A M E ;;
        C) suite C-refund C-dispute ;;
        S|S-offline|S-escrow|A|M|E|B|C-refund|C-dispute|D) suite "$task" ;;
        *) stage "$task" ;;
    esac
done
((status == 0)) || exit "$status"
echo "PASS $* in ${SECONDS}s" | tee "$O/PASS"
