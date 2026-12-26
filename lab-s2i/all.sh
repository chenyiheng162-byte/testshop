#!/bin/bash
# three rounds of every scenario, at most 8 labs at a time. Every lab has its own build and ports
cd "$(dirname "$0")"; mkdir -p run; set -e; K=keep-index.patch; I=ipc-replies.patch; p=20000; jobs=()
b() { n=$1; s=$2; shift 2; for r in 1 2 3; do p=$((p+300)); bash build.sh $n-$s-$r $p "$@"; jobs+=("LABPORT=$p timeout 1500 python3 gui.py out-$n-$s-$r $s run/$n-$s-$r $((p+150)) > run/$n-$s-$r.log 2>&1"); done; }
for s in restart blip; do b main $s; b ipc $s $I; b keep $s $K; b all $s $K $I; done
b all delist $K $I; b all two $K $I
bash build.sh ipcbig 19200 $I; bash build.sh mainbig 19400; set +e
printf '%s\n' "${jobs[@]}" | xargs -P8 -d '\n' -I{} bash -c '{}'
for f in run/*.log; do echo "== $f"; cut -c1-170 $f; done
for o in mainbig ipcbig; do for i in 1 2 3; do echo "== $o $i"; timeout 60 out-$o/big; done; done
