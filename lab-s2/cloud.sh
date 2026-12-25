#!/bin/bash
# after the README build of main: build the GUI with the rig for main and for each patch set, run them on this machine
set -eo pipefail; NS=$PWD; export LAB=$NS/lab-s2; J=$(nproc); mkdir -p /tmp/pb logs; protoc --python_out=/tmp/pb -I proto proto/message.proto
unit() { # NAME patches...
  n=$1; shift; git checkout -q -- src qml; for p in "$@"; do git apply --verbose lab-s2/$p; done; git diff --stat -- src qml
  python3 - <<'P'
u=open('src/gui/user_manager.cpp').read(); o='neroshop::UserManager::hasFavorited(const QString& listing_key) {\n    if (!_user) throw std::runtime_error("neroshop::User is not initialized");'; assert u.count(o)==1
# LAB ONLY: the rig is not logged in, and the catalog page asks for favorites
open('src/gui/user_manager.cpp','w').write(u.replace(o,o.split('\n')[0]+'\n    if (!_user) return false;'))
s=open('src/gui/main.cpp').read(); a='int main(int argc'; assert s.count('return app.exec();')==1
s=s.replace(a,'#include "../../lab-s2/rig.inc"\n'+a,1).replace('return app.exec();','return run_rig(app, rootObject);'); open('src/gui/main.cpp','w').write(s)
P
  (cd build && make -j$J) > logs/rig-$n.log 2>&1 || { grep -n 'error' logs/rig-$n.log | head -20; tail -20 logs/rig-$n.log; exit 1; }
  mkdir -p /tmp/gui-$n; cp "$(find build -name neroshop -type f -perm -u+x | head -1)" /tmp/gui-$n/; cp lab-s2/fakedaemon.py /tmp/gui-$n/neroshopd; chmod +x /tmp/gui-$n/neroshopd; echo "RESULT built $n"
}
unit main
unshare -n bash lab-s2/run.sh main
unit debounce search-debounce.patch
unshare -n bash lab-s2/run.sh debounce
unit all keep-index.patch search-debounce.patch ipc-replies.patch search-async.patch network-status.patch recent-listings.patch
unshare -n bash lab-s2/run.sh all
mkdir -p logs/runs; cp -r /tmp/gui-*/*.txt logs/runs/ 2>/dev/null || true; for n in main debounce all; do mkdir -p logs/runs/$n; cp /tmp/gui-$n/*.txt logs/runs/$n/; done
