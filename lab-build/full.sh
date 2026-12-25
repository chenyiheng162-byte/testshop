#!/bin/bash
# full.sh <checkout of the PR> <patch with the commits that are not pushed yet> <log dir>
# README steps 3 to 5, then every target. A target that fails is built from main as well:
# FAIL = main builds it and the PR does not, SAME = neither builds it, INCONCLUSIVE = the build never got to neroshop
set -eo pipefail
NS=$1; PATCH=$2; LOGS=$3; J=$(nproc); DL=${DL:-/tmp/dl}
mkdir -p "$LOGS" "$DL"; export PATH=/usr/lib/ccache:/usr/lib/ccache/bin:$PATH
say() { echo "RESULT $*" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"; }
early() { say "INCONCLUSIVE: $1 does not build here, neroshop was not reached"; grep -n 'error' "$2" | head -20 || true; tail -30 "$2"; exit 1; }

cd "$NS"; MAIN=${MAIN:?}
git update-index -q --refresh || true
git apply --index "$PATCH"
git -c user.name=ci -c user.email=ci@localhost commit -qm "commits under test"
PR=$(git rev-parse HEAD); [ "$PR" != "$MAIN" ]

cd "$DL"
curl -fsSLO https://github.com/libexpat/libexpat/releases/download/R_2_4_8/expat-2.4.8.tar.bz2; tar xf expat-2.4.8.tar.bz2
curl -fsSLO https://www.nlnetlabs.nl/downloads/unbound/unbound-1.22.0.tar.gz; tar xf unbound-1.22.0.tar.gz
(cd expat-2.4.8 && ./configure --enable-static --disable-shared && make -j$J && make install) > "$LOGS/expat.log" 2>&1 || early expat "$LOGS/expat.log"
(cd unbound-1.22.0 && ./configure --with-libexpat=/usr --with-ssl=/usr --enable-static-exe && make -j$J && make install) > "$LOGS/unbound.log" 2>&1 || early unbound "$LOGS/unbound.log"
ldconfig

cd "$NS/external/monero-cpp/external/monero-project"
make release-static -j$J > "$LOGS/monero.log" 2>&1 || early monero-project "$LOGS/monero.log"
cd "$NS"; mkdir -p build
(cd external && cmake . && (make -j$J || make)) > "$LOGS/external.log" 2>&1 || early external/ "$LOGS/external.log"

BAD=0
# build <version> <name> <targets> <cmake options...>
build() {
  local v=$1 name=$2 targets=$3; shift 3
  (cd build && cmake .. "$@" && make -k -j$J $targets) > "$LOGS/$v-$name.log" 2>&1
}
check() {
  local name=$1
  git checkout -q -f "$PR"
  if build pr "$@"; then say "PASS $name"; return; fi
  grep -n 'error\|undefined reference' "$LOGS/pr-$name.log" | head -20 || true
  git checkout -q -f "$MAIN"
  if build main "$@"; then say "FAIL $name: main builds, the PR does not"; BAD=1
  else say "SAME $name: main does not build here either"; [ "$name" != daemon ] || BAD=1; fi # green must mean that neroshopd was built
}
check daemon neroshopd -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=OFF
D=$(find build -name neroshopd -type f | head -1); [ -z "$D" ] || { "$D" --version || true; ldd "$D" | grep 'not found' || true; }
check gui neroshop -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=OFF
check cli neroshop-console -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=ON -DNEROSHOP_BUILD_TESTS=OFF
check tests all -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=ON
exit $BAD
