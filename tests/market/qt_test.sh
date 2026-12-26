# Source from the repository root. Qt 5.15, pkg-config and SQLite development files.
# Each test runs with a private configuration directory and no display server.
set -eu
build=$(mktemp -d ./gui-test.XXXXXXXX)
trap 'rm -rf "$build"' EXIT
export TMPDIR="$PWD/$build"

qt_moc() {
    if [ -z "${MOC:-}" ]; then
        MOC="$(pkg-config --variable=host_bins Qt5Core)/moc"
        if [ ! -x "$MOC" ]; then MOC=moc; fi
    fi
    moc_flags=$(pkg-config --cflags Qt5Test Qt5Qml Qt5Concurrent)
    nice -n 15 "$MOC" $moc_flags -Isrc -Isrc/gui -I"$build" "$@"
}

qt_run() {
    name=$1
    shift
    flags=$(pkg-config --cflags Qt5Test Qt5Qml Qt5Concurrent sqlite3)
    libs=$(pkg-config --libs Qt5Test Qt5Qml Qt5Concurrent sqlite3)
    qt_moc "tests/market/$name.cpp" -o "$build/$name.moc"
    nice -n 15 "${CXX:-c++}" -std=c++17 -pthread -fPIC -DNEROSHOP_USE_QT -DFMT_HEADER_ONLY \
        -I"$build" -Isrc -Isrc/gui -isystem external/json/single_include -isystem external/fmt/include \
        $flags "tests/market/$name.cpp" "$@" -o "$build/$name" $libs
    HOME=$TMPDIR XDG_CONFIG_HOME=$TMPDIR XDG_CACHE_HOME=$TMPDIR QML_DISABLE_DISK_CACHE=1 \
        nice -n 15 timeout 30s "$build/$name"
}
