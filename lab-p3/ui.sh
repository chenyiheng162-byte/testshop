# CI only: real GUI under Xvfb. No tor and no neroshopd here, so nothing joins the p2p network
export DISPLAY=:9 HOME=$PWD/home LIBGL_ALWAYS_SOFTWARE=1 ASAN_OPTIONS=detect_leaks=0
printf "#!/bin/sh\nexec sleep 600\n" > bin/neroshopd; chmod +x bin/neroshopd
unset XDG_CONFIG_HOME XDG_DATA_HOME; mkdir -p home/.config/neroshop/{datastore,keys} home/neroshop/wallet shots; chmod +x bin/neroshop; Xvfb :9 -screen 0 1400x900x24 >/dev/null 2>&1 & sleep 2; openbox >/dev/null 2>&1 & sleep 1
C=$HOME/.config/neroshop/neroshop.conf
shot() { import -window root shots/$1.png; }
start() { (cd bin && exec stdbuf -oL ./neroshop) > shots/$1.log 2>&1 & P=$!; sleep 15; kill -0 $P && echo "running $1" || { echo "DIED $1"; tail -30 shots/$1.log; }; }
conf() { echo "conf[$1]: $(grep -h price_source $C)"; }
python3 lab-p3/db.py $HOME/.config/neroshop/datastore/data.sqlite3
source lab-p3/steps.sh
