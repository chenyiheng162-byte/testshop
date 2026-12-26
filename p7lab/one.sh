#!/bin/bash
# one.sh NAME SCENARIO SELLER_BUILD [key=value...]  in its own network namespace
n=$1 sc=$2 v=$3; shift 3; mkdir -p run; sudo unshare -n sh -c "ip link set lo up; exec python3 p7lab/lab.py $sc out-$v/labd run/$n 41090 $*" > run/$n.log 2>&1
echo "=== $n ($sc $v $*)"; grep -aE 'RESULT|have |stop |assert|Error' run/$n.log | grep -v 'duplicate rows' | tail -14; echo "duplicate rows in $(grep -c 'duplicate rows' run/$n.log) nodes"; grep -a exits run/$n.log | cut -c1-900 | tr -d "()'" | grep -oE '[a-z0-9]+, (exit [-0-9]+|KILLED)' | grep -v 'exit 0' | tr '\n' ' '; sudo grep -la 'ThreadSanitizer: \|terminating\|terminate called' run/$n/*/out.txt; true
