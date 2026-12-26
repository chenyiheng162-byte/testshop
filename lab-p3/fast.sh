set -eo pipefail
P=src/core/price_api; I="-Iexternal/json/single_include -Iexternal/fmt/include"
echo "== offline test, no Qt"
g++ -std=c++17 -Wall -Wextra -fsanitize=address,undefined $I tests/haveno_price_test.cpp $P/haveno/haveno.cpp -o hpt && ./hpt
echo "== offline test, haveno.cpp built with Qt"
Q="-DNEROSHOP_USE_QT -fPIC $(pkg-config --cflags Qt5Core Qt5Network)"; L="$(pkg-config --libs Qt5Core Qt5Network)"
g++ -std=c++17 -Wall -Wextra $Q $I tests/haveno_price_test.cpp $P/haveno/haveno.cpp -o hptq $L && ./hptq | tail -1
echo "== real requests with Qt $(pkg-config --modversion Qt5Core)"
g++ -std=c++17 -w -g $Q $I lab-p3/qtlive.cpp $(find $P -name '*.cpp') external/fmt/src/format.cc -o qtlive $L
date -u; ./qtlive || echo "EXIT $?"
curl -s 'https://api.kraken.com/0/public/Ticker?pair=XMRUSD,XMREUR,XMRXBT' | python3 -c "import json,sys;[print('kraken',k,v['c'][0]) for k,v in json.load(sys.stdin)['result'].items()]"
echo "== server does not answer"
echo "203.0.113.1 haveno.markets" | sudo tee -a /etc/hosts >/dev/null; ./qtlive x
echo "== name does not resolve"
sed 's/^203.0.113.1 .*/0.0.0.0 haveno.markets/' /etc/hosts > /tmp/hosts.new; cat /tmp/hosts.new | sudo tee /etc/hosts >/dev/null; ./qtlive x
