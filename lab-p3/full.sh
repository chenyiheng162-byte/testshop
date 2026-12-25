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
cd $NS; mkdir -p build
b() { (cd build && cmake .. -DNEROSHOP_BUILD_GUI=ON -DNEROSHOP_BUILD_CLI=OFF -DNEROSHOP_BUILD_TESTS=OFF && make -j$J neroshop) > $L/$1.log 2>&1 || die $L/$1.log; echo "RESULT PASS $1"; }
b gui
cp "$(find build -name neroshop -type f -perm -u+x | head -1)" $L/neroshop
