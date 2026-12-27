#!/usr/bin/env bash
# Build from a prepared Ubuntu checkout or package a prior CMake build.
set -euo pipefail
umask 022
cd "$(dirname "$0")/../.."

fail() { printf '%s\n' "$*" >&2; exit 1; }

[[ $# == 0 || ( $# == 1 && $1 == --package-only ) ]] || fail "Usage: $0 [--package-only]"
[[ $(dpkg --print-architecture) == amd64 ]] || fail "Expected an amd64 Ubuntu system"
# Each Ubuntu release gets its own package, their library versions differ.
release=$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")
version=${NEROSHOP_DEB_VERSION:-0.1.0~alpha~ubuntu$release}
maintainer=${NEROSHOP_DEB_MAINTAINER:-Local package builder <root@localhost>}
# Some bundled projects still ask for CMake older than 3.5, which CMake 4 refuses.
export CMAKE_POLICY_VERSION_MINIMUM=${CMAKE_POLICY_VERSION_MINIMUM:-3.5}
[[ $version =~ ^[0-9][0-9a-zA-Z.+~-]*$ ]] || fail "Invalid package version"
dpkg --validate-version "$version"

if [[ $# == 0 ]]; then
    jobs=${CMAKE_BUILD_PARALLEL_LEVEL:-2}
    [[ $jobs =~ ^[1-9][0-9]*$ ]] || fail "Expected a positive job count"
    monero=external/monero-cpp/external/monero-project
    [[ -f $monero/CMakeLists.txt ]] || fail "Initialize external/monero-cpp recursively first"

    # Use static Monero archives with the release's shared system dependencies.
    cmake -S "$monero" -B "$monero/build/release" -DCMAKE_BUILD_TYPE=Release \
        -DARCH=default -DBUILD_SHARED_LIBS=OFF -DSTATIC=OFF -DBUILD_TESTS=OFF \
        -DMANUAL_SUBMODULES=ON -DSTACK_TRACE=OFF
    # Only the archives the client links against, not monerod or the CLI wallet.
    cmake --build "$monero/build/release" --parallel "$jobs" --target \
        wallet cryptonote_protocol rpc_base net lmdb easylogging hardforks device_trezor \
        multisig version randomx blocks checkpoints
    for archive in lib/libwallet.a src/device_trezor/libdevice_trezor.a external/db_drivers/liblmdb/liblmdb.a; do
        [[ -s $monero/build/release/$archive ]] || fail "Missing Monero archive: $archive"
    done

    # external/CMakeLists.txt writes archives to ../build. Generate the two
    # protobuf inputs explicitly because the pb target misspells its output path.
    mkdir -p build/pb
    protoc --proto_path=proto --cpp_out=build/pb proto/message.proto
    cmake -S external -B cmake-build-external -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_STANDARD=17
    cmake --build cmake-build-external --parallel "$jobs" --target monero-cpp qrcodegen sqlite3 lua fmt

    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
        -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=OFF \
        -DNEROSHOP_USE_QT=ON -DNEROSHOP_USE_PROTOBUF=ON
    cmake --build build --parallel "$jobs" --target neroshop neroshopd
fi

mkdir -p dist
work=$(mktemp -d "$PWD/dist/.deb.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
stage=$work/root
usr=$stage/usr
app=$usr/lib/neroshop
doc=$usr/share/doc/neroshop

# Use CMake's install rules for both programs, launchers and icon.
cmake --install build --prefix "$usr" --strip
for program in neroshop neroshopd; do
    [[ -x $usr/bin/$program && -s $usr/share/applications/$program.desktop ]] ||
        fail "Missing installed $program or desktop file"
done
[[ -s $usr/share/icons/hicolor/256x256/apps/neroshop.png ]] || fail "Missing icon"
mkdir -p "$app" "$doc" "$stage/DEBIAN" "$work/debian"
mv "$usr/bin/neroshop" "$usr/bin/neroshopd" "$app/"
install -m 0755 packaging/linux/neroshop "$usr/bin/neroshop"
ln -s ../lib/neroshop/neroshopd "$usr/bin/neroshopd"

install -m 0644 LICENSE "$doc/copyright"
monero=external/monero-cpp/external/monero-project
# The Monero archives carry their own vendored libraries with separate notices.
for dir in external/{monero-cpp,cxxopts,fmt,json,stduuid,subprocess.h} assets/fonts/FontAwesome \
    "$monero" "$monero"/external/{randomx,db_drivers/liblmdb,easylogging++,trezor-common}; do
    for notice in "$dir"/LICENSE* "$dir"/COPYING* "$dir"/COPYRIGHT*; do
        [[ -f $notice ]] || continue
        install -m 0644 "$notice" "$doc/${dir##*/}-${notice##*/}"
    done
done
sed -n '1,/\*\//p' external/QR-Code-generator/cpp/qrcodegen.hpp > "$doc/qrcodegen-LICENSE"
sed -n '/^\* Copyright (C)/,/\*\//p' external/lua/src/lua.h > "$doc/lua-LICENSE"

# QML imports, SVG/image plugins, pgrep and tor are invisible to the ELF scanner.
cat > "$work/debian/control" <<'SOURCE'
Source: neroshop
Section: net
Priority: optional
Maintainer: Local package builder <root@localhost>

Package: neroshop
Architecture: any
Description: NeroShop desktop client and local daemon
SOURCE
shlibs=$(cd "$work" && dpkg-shlibdeps -O -e"$app/neroshop" -e"$app/neroshopd")
[[ $shlibs == shlibs:Depends=?* ]] || fail "Could not determine shared library dependencies"
cat > "$stage/DEBIAN/control" <<CONTROL
Package: neroshop
Version: $version
Section: net
Priority: optional
Architecture: amd64
Maintainer: $maintainer
Depends: ${shlibs#shlibs:Depends=}, ca-certificates, procps, tor, libqt5svg5, qt5-image-formats-plugins, qml-module-qt-labs-platform, qml-module-qtgraphicaleffects, qml-module-qtquick2, qml-module-qtquick-controls, qml-module-qtquick-controls2, qml-module-qtquick-dialogs, qml-module-qtquick-layouts, qml-module-qtquick-shapes, qml-module-qtquick-window2
Description: NeroShop desktop client and local daemon
 A Qt Quick client and daemon for the NeroShop peer-to-peer marketplace.
CONTROL

filename=neroshop_${version}_amd64.deb
dpkg-deb --build --root-owner-group "$stage" "$work/$filename"
mv "$work/$filename" "dist/$filename"
printf 'Built dist/%s\n' "$filename"
