set -eo pipefail
J=$(nproc); L=$PWD/logs; mkdir -p $L; NS=$PWD
die() { grep -n 'error' $1 | head -20; tail -20 $1; exit 1; }
cd /tmp
curl -fsSLO https://github.com/libexpat/libexpat/releases/download/R_2_4_8/expat-2.4.8.tar.bz2; tar xf expat-2.4.8.tar.bz2
curl -fsSLO https://www.nlnetlabs.nl/downloads/unbound/unbound-1.22.0.tar.gz; tar xf unbound-1.22.0.tar.gz
(cd expat-2.4.8 && ./configure --enable-static --disable-shared && make -j$J && make install) > $L/expat.log 2>&1 || die $L/expat.log
(cd unbound-1.22.0 && ./configure --with-libexpat=/usr --with-ssl=/usr --enable-static-exe && make -j$J && make install) > $L/unbound.log 2>&1 || die $L/unbound.log
ldconfig
cd $NS/external/monero-cpp/external/monero-project; make release-static -j$J > $L/monero.log 2>&1 || die $L/monero.log
cd $NS/external; (cmake . && (make -j$J || make)) > $L/external.log 2>&1 || die $L/external.log
cd $NS; mkdir -p build py; protoc --python_out=py -Iproto proto/message.proto
b() { (cd build && cmake .. -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=$2 && make -j$J $3) > $L/$1.log 2>&1 || die $L/$1.log; echo "RESULT PASS $1"; }
run() ( # subshell: HOME must not leak into the git commands
  export HOME=$NS/home-$1-$2 QT_QPA_PLATFORM=offscreen; mkdir -p $HOME/.config/neroshop/datastore
  python3 lab-s1/lab-daemon.py $HOME/.config/neroshop/datastore/data.sqlite3 py & D=$!; sleep 2
  echo "== $1 round $2"; timeout 30 ./neroshop-$1 --search shoes "red shoes" "mouse wireless" '15" case' "footwear red" "Joyner's" "joyner's album" t-shirt "t-shirt black" urn:isbn urn:isbn:12345 "urn:isbn:12345 book" sku_99 "lamp sku_99" AB-12 "rock'n'roll" "red mouse" "" "&" 初音 2>&1 | grep -a 'SEARCH\|rror\|sqlite' | tee out-$1-$2.txt || true
  test $(grep -c '^SEARCH' out-$1-$2.txt) = 20 || { echo "missing results"; exit 1; }
  kill $D; wait $D 2>/dev/null || true
)
python3 lab-s1/lab-harness.py
bin() { cp "$(find build -name neroshop -type f -perm -u+x | head -1)" neroshop-$1; }
git diff --stat $BASE $TIP
b gui-new OFF neroshop; bin new
git checkout -q $BASE -- src/gui/backend.cpp; b gui-base OFF neroshop; bin base
git checkout -q $TIP -- src/gui/backend.cpp
for i in 1 2 3 4 5; do run base $i; run new $i; for v in new base; do diff <(grep ^SEARCH out-$v-1.txt) <(grep ^SEARCH out-$v-$i.txt); done; done
echo "RESULT gui 5/5 identical"
b cmake-test ON search_query_test; "$(find . -name search_query_test -type f -perm -u+x | head -1)" | tail -1
