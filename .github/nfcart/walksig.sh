#!/bin/bash
# old program first, then the new one on the same data. usage: walksig.sh <old bin> <new bin> <out>
set -u
OLD=$1; NEW=$2; O=$3; T=$(dirname "$(readlink -f "$0")")
export QT_QUICK_BACKEND=software NS_WORK=/tmp/walk-sig NS_SHOTS=$O NS_BENCH=$T/walk.qml
rm -rf "$HOME/.config/neroshop" "$NS_WORK"; mkdir -p "$NS_WORK" "$O"
up() { (cd $1 && NS_IPC_PORT=50882 exec stdbuf -oL ./neroshopd) > $O/daemon-$2.log 2>&1 &
  for i in $(seq 90); do ss -ltn | grep -q ':50882' && break; sleep 1; done
  python3 $T/relay.py 50880 50882 & for i in $(seq 20); do ss -ltn | grep -q ':50880' && break; sleep 1; done; }
down() { pkill -f relay.py; pkill -x neroshopd; for i in $(seq 40); do pgrep -x neroshopd > /dev/null || break; sleep .5; done; pkill -9 -x neroshopd; sleep 1; }
go() { (cd $1 && NS_RUN=$2 NS_FAULT=$NS_WORK/fault timeout 420 xvfb-run -a -s "-screen 0 1600x1200x24" stdbuf -oL ./neroshop) > $O/$2.log 2>&1; rc=$?
  echo "== $2 exit $rc"; grep -a '^BENCH' $O/$2.log | grep -v 'daemon put reply' | cut -c1-300; [ $rc = 0 ] || tail -15 $O/$2.log; }
up $OLD old; go $OLD sig-oldseed; cp -r $HOME/.config/neroshop /tmp/cfg-old; go $OLD sig-oldtamper; down
rm -rf $HOME/.config/neroshop; cp -r /tmp/cfg-old $HOME/.config/neroshop
python3 - "$NS_WORK/data.json" <<'P'
import sqlite3,json,sys,os,glob
d=json.load(open(sys.argv[1]))
for f in glob.glob(os.path.expanduser('~/.config/neroshop/**/*.sqlite3'),recursive=True):
    c=sqlite3.connect(f)
    if c.execute("select count(*) from sqlite_master where name='hash_table'").fetchone()[0]:
        v=json.loads(c.execute('select value from hash_table where key=?',(d['userB'],)).fetchone()[0]); v['public_key']='EVIL'
        c.execute('update hash_table set value=? where key=?',(json.dumps(v,separators=(',',':'),sort_keys=True),d['userB'])); c.commit(); print('swapped public key of B in',os.path.basename(f))
P
up $NEW new; go $NEW sig-new; down; grep -a "verify:\|validate:" $O/daemon-new.log | sort | uniq -c | head
grep -aq 'SIG ALL PASSED' $O/sig-new.log
