#!/bin/bash
# the debounce rig inside the real GUI, against a stand-in daemon, no network
set -o pipefail; J=$(nproc); export LAB=/tmp/lab; mkdir -p /tmp/pb logs; protoc --python_out=/tmp/pb -I proto proto/message.proto
for v in "main origin/nf/y1-main 5" "debounce origin/nf/y1-b-debounce 5" "chain origin/nf/y1-chain 3" "chaindeb origin/nf/y1-chain-debounce 3"; do set -- $v; n=$1
  git checkout -qf $2
  python3 - <<'P'
u=open('src/gui/user_manager.cpp','rb').read().decode(); o='neroshop::UserManager::hasFavorited(const QString& listing_key) {'; assert u.count(o)==1
a=u.index(o); b=u.index('if (!_user) throw std::runtime_error("neroshop::User is not initialized");',a)
u=u[:b]+'if (!_user) return false;'+u[b+len('if (!_user) throw std::runtime_error("neroshop::User is not initialized");'):]
open('src/gui/user_manager.cpp','wb').write(u.encode())
s=open('src/gui/main.cpp','rb').read().decode(); a='int main(int argc'; assert s.count('return app.exec();')==1
s=s.replace(a,'#include "/tmp/lab/rig.inc"\n'+a,1).replace('return app.exec();','return run_rig(app, rootObject);'); open('src/gui/main.cpp','wb').write(s.encode())
P
  (cd build && cmake .. > ../logs/rigc-$n.log 2>&1 && make -j$J neroshop > ../logs/rig-$n.log 2>&1) || { echo "BUILD FAIL rig $n"; grep -n error logs/rig-$n.log | head; continue; }
  mkdir -p /tmp/gui-$n; cp "$(find build -name neroshop -type f -perm -u+x | head -1)" /tmp/gui-$n/; cp /tmp/lab/fakedaemon.py /tmp/gui-$n/neroshopd; chmod +x /tmp/gui-$n/neroshopd
  N=$3 T=3 unshare -n bash /tmp/lab/run.sh $n
  mkdir -p logs/runs/$n; cp /tmp/gui-$n/*.txt logs/runs/$n/
done
git checkout -qf origin/nf/y1-main
