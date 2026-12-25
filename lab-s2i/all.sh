#!/bin/bash
# three rounds of every scenario, at most 8 labs at a time. Every lab has its own build and ports
cd "$(dirname "$0")"; mkdir -p run; set -e; K=keep-index.patch; I=ipc-replies.patch; p=20000; jobs=()
b() { n=$1; s=$2; shift 2; for r in 1 2 3; do p=$((p+300)); bash build.sh $n-$s-$r $p "$@"; jobs+=("LABPORT=$p timeout 1500 python3 gui.py out-$n-$s-$r $s run/$n-$s-$r $((p+150)) > run/$n-$s-$r.log 2>&1"); done; }
for s in restart blip; do b main $s; b fix $s $K; b p371 $s pr371.diff; b p371fix $s pr371.diff $K; done
b main two; b ipc two $I; b all two $K $I
b fix delist $K; FASTLOST=1 b fixfast lost $K
bash build.sh async 19000 $I search-debounce.patch search-async.patch; bash build.sh ipcbig 19200 $I; bash build.sh mainbig 19400; set +e
printf '%s\n' "${jobs[@]}" | xargs -P8 -d '\n' -I{} bash -c '{}'
for f in run/*.log; do echo "== $f"; cut -c1-170 $f; done
for o in mainbig ipcbig; do echo "== $o"; timeout 60 out-$o/big; done; for i in 1 2 3; do echo "== turns, ThreadSanitizer, $i"; timeout 100 setarch -R out-async/turns 2>&1 | grep -v "^recv" | tail -30; echo "exit ${PIPESTATUS[0]}"; done
