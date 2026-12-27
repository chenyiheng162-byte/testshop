#!/usr/bin/env bash
# Inspect the artifact without starting any of its programs.
set -euo pipefail
export LC_ALL=C
[[ $# == 1 ]] || { echo "Usage: $0 package.deb" >&2; exit 1; }
pkg=$(realpath "$1")
unpack=$(mktemp -d)
trap 'rm -rf -- "$unpack"' EXIT
dpkg-deb --info "$pkg"
[[ $(dpkg-deb -f "$pkg" Package) == neroshop && $(dpkg-deb -f "$pkg" Architecture) == amd64 ]]
dpkg-deb --extract "$pkg" "$unpack"
usr=$unpack/usr
for program in neroshop neroshopd; do
    [[ -x $usr/bin/$program && -x $usr/lib/neroshop/$program ]]
    readelf -h "$usr/lib/neroshop/$program" | grep -F 'Advanced Micro Devices X86-64'
    desktop-file-validate "$usr/share/applications/$program.desktop"
done
[[ $usr/bin/neroshopd -ef $usr/lib/neroshop/neroshopd ]]
[[ -s $usr/share/icons/hicolor/256x256/apps/neroshop.png ]]
[[ -s $usr/share/doc/neroshop/copyright ]]
for notice in monero-project-LICENSE randomx-LICENSE liblmdb-LICENSE qrcodegen-LICENSE lua-LICENSE; do
    [[ -s $usr/share/doc/neroshop/$notice ]] || { echo "Missing notice: $notice" >&2; exit 1; }
done
ls "$usr/share/doc/neroshop"
sh -n "$usr/bin/neroshop"
apt-get --simulate --no-install-recommends install "$pkg"
