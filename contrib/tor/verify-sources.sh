#!/usr/bin/env bash
# Check the upstream signature of each release archive named in build.sh, then
# compare the archive with the digest recorded in pins.env. Needs gpg and curl.
# Run this when a version changes. The build itself only checks the digests.
set -euo pipefail
export LC_ALL=C
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export GNUPGHOME=$work/gnupg
mkdir -m 700 "$GNUPGHOME"

get() { curl --disable -fsSL --retry 3 --proto '=https' --proto-redir '=https' --max-time 300 -o "$work/$1" "$2"; }
url() { sed -n "s/^fetch $1 \([^ ]*\) .*/\1/p" "$here/build.sh"; }
key() { get "$1.asc" "https://keyserver.ubuntu.com/pks/lookup?op=get&options=mr&search=0x$1" && gpg --batch -q --import "$work/$1.asc"; }

# Primary key fingerprints accepted for each project.
# OpenSSL: https://openssl-library.org/source/
openssl_keys=B146647E45A7B33947AB226B2A2C87D161692D40
# libevent: Nick Mathewson, listed among Tor's release keys.
libevent_keys=2133BC600AB133E1D826D173FE43009C4607B1FB
# zlib: Mark Adler. The key ID is registered on github.com/madler; the
# zlib.net page does not print a fingerprint.
zlib_keys=5ED46A6721D365587791E2AA783FCD8E58BCAFBA
# Tor: README.md of https://gitlab.torproject.org/tpo/core/tor
tor_keys="514102454D0A87DB0767A1EBBE6A0531C18A9179 B74417EDDF22AC9F9E90F49142E86A2A11F48D36 2133BC600AB133E1D826D173FE43009C4607B1FB"

get openssl-pubkeys.asc https://openssl-library.org/source/pubkeys.asc
gpg --batch -q --import "$work/openssl-pubkeys.asc"
for fpr in $zlib_keys $tor_keys; do key "$fpr"; done

# verify NAME SIGNATURE SIGNED_FILE ACCEPTED_KEYS...
verify() {
    local name=$1 sig=$2 data=$3 status fpr
    shift 3
    status=$(gpg --batch --status-fd 1 --verify "$sig" "$data" 2>"$work/gpg.log") || true
    cat "$work/gpg.log"
    [[ $status != *"[GNUPG:] BADSIG"* ]] || { echo "$name: BAD signature" >&2; exit 1; }
    for fpr in $(awk '$2 == "VALIDSIG" { print $NF }' <<< "$status"); do
        [[ " $* " == *" $fpr "* ]] && { echo "SIGNATURE ok $name $fpr"; return; }
    done
    echo "$name: no valid signature by an accepted key" >&2
    printf '%s\n' "$status" >&2
    exit 1
}

for name in openssl libevent zlib tor; do
    source=$(url $name)
    [[ -n $source ]] || { echo "No URL for $name" >&2; exit 1; }
    get "$name.tar.gz" "$source"
    pin=$(sed -n "s/^$(tr a-z A-Z <<< $name)_SHA256=//p" "$here/pins.env")
    sum=$(sha256sum < "$work/$name.tar.gz")
    [[ ${sum%% *} == "$pin" ]] || { echo "$name: SHA-256 ${sum%% *} differs from pins.env" >&2; exit 1; }
    case $name in
        tor) # Tor signs a checksum file, not the archive.
            get tor.sha256sum "$source.sha256sum"
            get tor.sha256sum.asc "$source.sha256sum.asc"
            verify tor "$work/tor.sha256sum.asc" "$work/tor.sha256sum" $tor_keys
            [[ $(awk '{ print $1 }' "$work/tor.sha256sum") == "$pin" ]] || { echo 'tor: signed digest differs from pins.env' >&2; exit 1; } ;;
        *)
            keys=${name}_keys
            get "$name.sig" "$source.asc"
            verify $name "$work/$name.sig" "$work/$name.tar.gz" ${!keys} ;;
    esac
    echo "SHA256 ok $name $pin $source"
done
