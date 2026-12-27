#!/bin/bash
# Usage: bash one-login.sh /tmp/bins /tmp/login-out
# Each of base, old, new contains neroshop built with login-hook.py. Use one
# base/neroshopd and one fixture throughout, and a fresh GUI for every sample.
set -euo pipefail
BINS=$(realpath "${1:?expected binaries directory}")
T=$(dirname "$(realpath "$0")")
mkdir -p "${2:?expected output directory}"
O=$(realpath "$2")
if compgen -G "$O/*-r*.log" >/dev/null; then
    echo "Use a fresh output directory to avoid mixing samples." >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
status=0
# The daemon hardcodes /home/<user>/.config. Hide the runner's config only
# inside the private mount namespace. Keep fixture data out of the artifacts.
mkdir -p "$work/home/.config/neroshop" "/home/$(id -un)/.config"
sudo -n timeout -k 5 1480 unshare --net --mount --pid --fork --kill-child --mount-proc bash -euc '
    ip link set lo up
    mount --bind "$1/home/.config" "/home/$SUDO_USER/.config"
    tc qdisc add dev lo root netem delay 100ms
    tc qdisc show dev lo
    exec sudo -n -u "$SUDO_USER" env HOME="$1/home" XDG_CONFIG_HOME="$1/home/.config" \
        nice -n 15 xvfb-run -a bash -es -- "$@"
' _ "$work" "$T" "$BINS" "$O" <<'RUN' || status=$?
set -euo pipefail
export NS_WORK=$1 QT_QUICK_BACKEND=software
T=$2 BINS=$3 O=$4
for kind in base old new; do
    (cd "$BINS/$kind" && ldd ./neroshop) > "$O/$kind-ldd.txt"
    nm -D --undefined-only "$BINS/$kind/neroshop" > "$NS_WORK/symbols"
    if ! grep -E 'libcrypto\.so[^ ]* => /' "$O/$kind-ldd.txt" ||
       ! grep -E ' U RSA_generate_key_ex(@.*)?$' "$NS_WORK/symbols"; then
        echo "$kind: need shared libcrypto for LD_PRELOAD. Relink with -DOPENSSL_USE_STATIC_LIBS=OFF and check nm -D neroshop for U RSA_generate_key_ex." >&2
        exit 1
    fi
done
cc -O2 -shared -fPIC "$T/login_rsa.c" -ldl -o "$NS_WORK/login_rsa.so"

cd "$BINS/base"
stdbuf -oL ./neroshopd > "$O/daemon.log" 2>&1 </dev/null &
daemon=$!
trap 'kill "$daemon" 2>/dev/null || true' EXIT
for ((i=0; i<60; ++i)); do
    kill -0 "$daemon"
    if ss -Hltn 'sport = :50880' | grep -q .; then break; fi
    sleep 1
done
# Keep the daemon alive between GUIs, even during a long wallet open.
exec 9<>/dev/tcp/127.0.0.1/50880
NS_BENCH="$T/login-setup.qml" NS_KIND=base timeout -k 2 90 ./neroshop > "$O/setup.log" 2>&1 </dev/null
test -s "$NS_WORK/data.json" || { tail -30 "$O/setup.log"; exit 1; }

fixture() {
    # base removes a missing item at login. Restore all three rows every time,
    # putting the missing one last. Seed only the search index for catalog misses.
    python3 - "$1" <<'PY'
import json, os, sqlite3, sys
from pathlib import Path

db = Path.home() / '.config/neroshop/datastore'
made = json.loads((Path(os.environ['NS_WORK']) / 'data.json').read_text())
sold = made['sold']
missing = 'f' * 64
catalog = {f'badc0de{i:057x}' for i in range(10)}
with sqlite3.connect(db / 'data.sqlite3') as conn:
    cached = {key for key, in conn.execute('SELECT key FROM hash_table')}
    if len(sold) != 2 or len(set(sold)) != 2 or not cached.issuperset(sold) or cached & (catalog | {missing}):
        raise SystemExit('Expected two cached listings and no cached dummy keys')
    if sys.argv[1] == 'catalog':
        # Exactly ten misses on Home. The cart still sees both cached listings.
        conn.execute("DELETE FROM mappings WHERE content='listing'")
        conn.executemany("INSERT INTO mappings(search_term,key,content) VALUES ('bench',?,'listing')",
                         [(k,) for k in sorted(catalog)])
with sqlite3.connect(db / 'client.sqlite3') as conn:
    cart, = conn.execute('SELECT uuid FROM cart WHERE user_id=?', (made['buyer']['id'],)).fetchone()
    conn.execute('DELETE FROM cart_item WHERE cart_id=?', (cart,))
    conn.executemany('INSERT INTO cart_item(cart_id,listing_key,quantity,seller_id) VALUES (?,?,1,?)',
                     [(cart, k, made['seller']['id']) for k in sold + [missing]])
PY
}

export NS_BENCH="$T/login.qml"
left=120
for mode in cart catalog; do
    reps=30
    if [[ $mode == catalog ]]; then reps=10; fi
    for ((rep=1; rep<=reps; ++rep)); do
        for kind in base old new; do
            kill -0 "$daemon"
            fixture "$mode"
            cd "$BINS/$kind"
            tag=$kind-$mode-r$rep
            echo "$tag"
            # Give an unusually slow wallet open twice the remaining average
            # budget. The outer timeout still caps the entire measurement.
            limit=$(( 2 * (1460 - SECONDS) / left ))
            if ((limit < 1)); then exit 124; fi
            if ((limit > 25)); then limit=25; fi
            left=$((left - 1))
            rc=0
            timeout -k 1 "$limit" env NS_KIND="$kind" NS_CASE="$mode" \
                LD_PRELOAD="$NS_WORK/login_rsa.so" ./neroshop > "$O/$tag.log" 2>&1 </dev/null || rc=$?
            printf '\nBENCH exit %d\n' "$rc" >> "$O/$tag.log"
            if [[ $mode == cart && $rep == 1 && $rc == 0 ]] && ! grep -q 'BENCH rsa bits=4096 ' "$O/$tag.log"; then
                echo "$tag: no RSA-4096 trace. Check login, LD_PRELOAD and shared libcrypto." >&2
                exit 1
            fi
        done
    done
done
RUN
if [[ -f "$O/base-cart-r1.log" ]]; then
    nice -n 15 python3 "$T/summarize_login.py" "$O" | tee "$O/summary.md"
fi
exit "$status"
