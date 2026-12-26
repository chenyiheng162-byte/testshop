set -eo pipefail
J=$(nproc); NS=$PWD; mkdir -p logs; die() { grep -n 'error' $1 | head -20; tail -20 $1; exit 1; }
cd /tmp
curl -fsSLO https://github.com/libexpat/libexpat/releases/download/R_2_4_8/expat-2.4.8.tar.bz2; tar xf expat-2.4.8.tar.bz2
curl -fsSLO https://www.nlnetlabs.nl/downloads/unbound/unbound-1.22.0.tar.gz; tar xf unbound-1.22.0.tar.gz
(cd expat-2.4.8 && ./configure --enable-static --disable-shared && make -j$J && make install) > $NS/logs/expat.log 2>&1 || die $NS/logs/expat.log
(cd unbound-1.22.0 && ./configure --with-libexpat=/usr --with-ssl=/usr --enable-static-exe && make -j$J && make install) > $NS/logs/unbound.log 2>&1 || die $NS/logs/unbound.log
ldconfig
cd $NS/external/monero-cpp/external/monero-project; make release-static -j$J > $NS/logs/monero.log 2>&1 || die $NS/logs/monero.log
cd $NS/external; (cmake . && (make -j$J || make)) > $NS/logs/external.log 2>&1 || die $NS/logs/external.log
