#!/bin/bash
# restart-one: seed node gone, one of two nodes that know each other is restarted at once; does it keep its port and get a peer?
cd "$(dirname "$0")"; mkdir -p run; p=30000; jobs=()
for v in "main origin/nf/y1-main" "keepport origin/nf/y1-b-keepport" "chain origin/nf/y1-chain" "chainkp origin/nf/y1-chain-keepport"; do set -- $v
  for r in 1 2 3; do p=$((p+300)); bash build.sh $2 $1-$r $p || { echo "BUILD FAIL $1"; continue; }
    jobs+=("LABPORT=$p timeout 1400 python3 scen.py out-$1-$r/labd restart-one run/$1-$r $((p+150)) 720 > run/$1-$r.log 2>&1"); done
done
printf '%s\n' "${jobs[@]}" | xargs -P12 -d '\n' -I{} bash -c '{}'
for f in run/*.log; do echo "== $f"; grep -E 'RESULT|LAB' $f | cut -c1-200; grep -ho 'Listening on 127.0.0.1:[0-9]*' ${f%.log}/buyer/out.txt | tr '\n' ' '; echo; done
echo "== 200 starts in a row"; LABPORT=29000 bash build.sh origin/nf/y1-b-keepport starts 29000 && LABPORT=29000 timeout 600 python3 starts.py out-starts/labd run/starts 29150 200
