#!/usr/bin/env bash
# Usage: bash lab/build.sh checkout fresh-directory [lookup-ref [republish-ref]]
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "${1:?expected checkout with dependencies}" && pwd)
out=${2:?expected new build directory}
lookup=${3:-net/lookup-2}
main_rev=$(git -C "$repo" rev-parse --verify '4db5a3a2^{commit}')
lookup_rev=$(git -C "$repo" rev-parse --verify "$lookup^{commit}")
if [[ "$main_rev" == "$lookup_rev" ]]; then
    echo 'Refusing to compare a commit to itself' >&2
    exit 1
fi
for obj in external/monero-cpp/external/monero-project/build/release/lib/libwallet.a \
           build/libmonero-cpp.a build/libsqlite3.a build/libfmt.a; do
    test -f "$repo/$obj" || { echo "Missing prerequisite $repo/$obj (see README.md)" >&2; exit 1; }
done
mkdir "$out"
out=$(cd "$out" && pwd)
variants=(main lookup)
if [[ -n ${4:-} ]]; then variants+=(republish); fi
for variant in "${variants[@]}"; do
    ref=$main_rev
    if [[ "$variant" == lookup ]]; then ref=$lookup_rev; fi
    if [[ "$variant" == republish ]]; then
        ref=$(git -C "$repo" rev-parse --verify "$4^{commit}")
        [[ "$lookup_rev" != "$ref" ]] || { echo 'Expected a separate republish commit' >&2; exit 1; }
        git -C "$repo" merge-base --is-ancestor "$lookup_rev" "$ref"
    fi
    dest="$out/$variant"
    mkdir -p "$dest/build/pb"
    git -C "$repo" rev-parse --verify "$ref^{commit}" > "$dest/LAB_REVISION"
    git -C "$repo" archive "$(cat "$dest/LAB_REVISION")" -- CMakeLists.txt cmake src proto assets/CMakeLists.txt \
        | tar -x -C "$dest"
    ln -s "$repo/external" "$dest/external"
    for lib in libmonero-cpp.a libsqlite3.a libfmt.a; do
        ln -s "$repo/build/$lib" "$dest/build/$lib"
    done
    nice -n 15 python3 -B "$lab/prepare.py" "$dest"
    nice -n 15 protoc -I "$dest/proto" --cpp_out="$dest/build/pb" "$dest/proto/message.proto"
    nice -n 15 cmake -S "$dest" -B "$dest/build" -DCMAKE_BUILD_TYPE=Release \
        -DNEROSHOP_BUILD_GUI=OFF -DNEROSHOP_USE_LIBZMQ=OFF \
        -DNEROSHOP_USE_SYSTEM_SOCKETS=ON -DNEROSHOP_USE_PROTOBUF=ON
    nice -n 15 cmake --build "$dest/build" --target neroshopd --parallel "${JOBS:-2}"
    (cd "$out" && sha256sum "$variant/build/neroshopd" >> binaries.sha256)
done
