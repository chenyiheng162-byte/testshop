#!/usr/bin/env bash
# Native x86-64 Linux. Public, independently verified pins are required.
set -euo pipefail
export LC_ALL=C

die() { printf '%s\n' "$*" >&2; exit 1; }
[[ $# -eq 1 && -n $1 ]] || die "usage: $0 OUTPUT_DIRECTORY"
[[ $(uname -s) == Linux && $(uname -m) == x86_64 ]] || die 'Requires x86_64 Linux'

# The environment may override a recorded digest. A set but empty value fails.
while IFS='=' read -r name value; do
    [[ $name =~ ^[A-Z0-9_]+_SHA256$ ]] || continue
    [[ -n ${!name+set} ]] || declare "$name=$value"
done < "${BASH_SOURCE[0]%/*}/pins.env"

for name in OPENSSL_SHA256 LIBEVENT_SHA256 ZLIB_SHA256 TOR_SHA256; do
    [[ ${!name:-} =~ ^[0-9a-f]{64}$ ]] || die "Set $name to a reviewed lowercase SHA-256 digest"
done
notice=${MUSL_COPYRIGHT:-/usr/share/doc/musl/copyright}
[[ -f $notice && -s $notice && -r $notice ]] || die 'Set MUSL_COPYRIGHT to the musl copyright file'

work=$(mktemp -d "${TMPDIR:-/tmp}/neroshop-tor.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
stage=$work/stage
prefix=$stage/usr
mkdir -p "$prefix"

fetch() {
    local path="$work/$1.tar.gz" url="$2" pin="$3" sum
    curl --disable --fail --silent --show-error --location --retry 3 \
        --proto '=https' --proto-redir '=https' --connect-timeout 20 --max-time 300 \
        --output "$path" "$url"
    sum=$(sha256sum < "$path")
    [[ ${sum%% *} == "$pin" ]] || die "SHA-256 mismatch for $url"
    printf '%s  %s\n' "$pin" "$url" >> "$work/sources.sha256"
}

fetch openssl https://github.com/openssl/openssl/releases/download/openssl-3.5.10/openssl-3.5.10.tar.gz "$OPENSSL_SHA256"
fetch libevent https://github.com/libevent/libevent/releases/download/release-2.1.13-stable/libevent-2.1.13-stable.tar.gz "$LIBEVENT_SHA256"
fetch zlib https://github.com/madler/zlib/releases/download/v1.4/zlib-1.4.tar.gz "$ZLIB_SHA256"
fetch tor https://archive.torproject.org/tor-package-archive/tor-0.4.9.18.tar.gz "$TOR_SHA256"

# Do not unpack or execute anything until all four archives have passed.
for name in openssl libevent zlib tor; do
    mkdir "$work/$name"
    tar -xzf "$work/$name.tar.gz" --strip-components=1 -C "$work/$name"
done

# Keep the temporary staging path out of compiled-in runtime directories.
export CC=musl-gcc CFLAGS='-O2 -fstack-protector-strong'
export PKG_CONFIG_PATH= PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig" PKG_CONFIG_SYSROOT_DIR="$stage"
(
    cd "$work/openssl"
    # musl-gcc has no kernel headers (linux/mman.h) and musl has no ucontext.
    ./Configure linux-x86_64 --prefix=/usr --libdir=lib --openssldir=/etc/ssl \
        no-shared no-module no-dso no-tests \
        no-secure-memory no-afalgeng no-async
    make -j2 build_sw
    make DESTDIR="$stage" install_sw
)
(
    cd "$work/libevent"
    ./configure --prefix=/usr --enable-static --disable-shared --disable-openssl \
        --disable-samples --disable-libevent-regress
    make -j2
    make DESTDIR="$stage" install
)
(
    cd "$work/zlib"
    ./configure --prefix=/usr --static
    make -j2
    make DESTDIR="$stage" install
)
for lib in ssl crypto event z; do
    [[ -s $prefix/lib/lib$lib.a ]] || die "Missing static dependency lib$lib.a"
done
(
    cd "$work/tor"
    CPPFLAGS="-I$prefix/include" LDFLAGS="-L$prefix/lib -static" \
    ./configure --prefix=/usr --sysconfdir=/etc --localstatedir=/var --enable-static-tor \
        --enable-static-openssl --with-openssl-dir="$prefix" \
        --enable-static-libevent --with-libevent-dir="$prefix" \
        --enable-static-zlib --with-zlib-dir="$prefix" \
        --disable-systemd --disable-lzma --disable-zstd --disable-seccomp \
        --disable-asciidoc --disable-unittests
    make -j2 src/app/tor
)

binary=$work/tor/src/app/tor
elf=$(readelf -W -h -l -d "$binary")
[[ $elf =~ Class:.*ELF64 && $elf =~ Machine:.*X86-64 && \
   ( $elf =~ Type:[[:space:]]+EXEC || ( $elf =~ Type:[[:space:]]+DYN && $elf == *PIE* ) ) && \
   $elf != *INTERP* && $elf != *NEEDED* ]] || die 'Expected a static x86_64 Linux binary'
mkdir -p "$1/licenses"
install -m 644 "$notice" "$1/licenses/musl"
install -m 644 "$work/openssl/LICENSE.txt" "$1/licenses/openssl"
for name in libevent zlib tor; do
    install -m 644 "$work/$name/LICENSE" "$1/licenses/$name"
done
install -m 644 "$work/sources.sha256" "$1/sources.sha256"
install -m 755 "$binary" "$1/tor"
