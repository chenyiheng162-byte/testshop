#!/bin/bash
set -uo pipefail
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
ip link set lo up
test "$(ip -o link show | cut -d: -f2)" = " lo" || exit 1
test -z "$(ip route)" || exit 1
mkdir -p results work/empty
git rev-parse HEAD HEAD^{tree} |tee results/source
bad=0
run() {
  local n=$1
  shift
  local log=work/$n.log
  "$@" >"$log" 2>&1
  local r=$?
  printf '%s\t%d\n' "$n" "$r" |tee -a results/status.tsv
  if [ "$r" -ne 0 ]; then
    bad=1
    tail -25 "$log" |cut -c1-220
    grep -E 'error:|undefined reference|[A-Za-z]Error:|FAILED|not found|No such file|^FAIL|assertion failed' "$log" |head -12|cut -c1-235
  fi
}
suite(){
  local dir=$1
  cmake -S tests/$dir -B work/$dir -DNEROSHOP_BUILD_GUI=ON && cmake --build work/$dir -j3 && ctest --test-dir work/$dir -j2 --timeout 220 --output-on-failure
}
unit(){
  local n=$1
  shift
  g++ -std=c++17 -fPIC -Isrc -Iexternal/fmt/include -Iexternal/stduuid/include -Iexternal/stduuid -Iexternal/lua/src -Iexternal/json/single_include -DFMT_HEADER_ONLY "$@" -o work/$n -lssl -lcrypto -luuid -pthread &&
    (cd work && timeout 35 ./$n)
}
multi(){
  g++ -std=c++17 -Isrc tests/escrow_wallet/multisig_file_test.cpp src/core/wallet/monero/multisig_file.cpp -o work/multi -lcrypto && work/multi work/empty
}
prices(){
  for x in settings_manager currency_rate_provider; do moc -DNEROSHOP_USE_QT src/gui/$x.hpp -o work/moc_$x.cpp || return 1; done
  unit prices -DNEROSHOP_USE_QT tests/price_source_test.cpp src/core/price_api/currency_converter.cpp src/gui/{settings_manager,currency_rate_provider}.cpp work/moc_*.cpp $(pkg-config --cflags --libs Qt5Concurrent Qt5Qml)
}
for t in sam_client_regression sam_control_regression protobuf_replies_test; do run "$t" python3 tests/$t.py; done
for d in ipc openalias order_seal; do run $d suite $d; done
run inventory /usr/lib/qt5/bin/qmltestrunner -input tests/qml
run photo unit photo tests/images/product_photo.cpp src/core/crypto/sha3.cpp $(pkg-config --cflags --libs Qt5Gui)
run image_validation unit image_validation tests/image_validation.cpp src/core/crypto/sha3.cpp
run search unit search tests/search_query_test.cpp $(pkg-config --cflags --libs Qt5Core sqlite3)
run haveno unit haveno -DNEROSHOP_USE_QT tests/haveno_price_test.cpp src/core/price_api/haveno/haveno.cpp $(pkg-config --cflags --libs Qt5Network)
run price_source prices
run uuid unit uuid -DUUID_SYSTEM_GENERATOR tests/uuid_test.cpp
run multisig_file multi
for n in encrypt_decrypt_test sign_verify_test sign_verify_test_yuriio147; do run "$n" unit "$n" tests/$n.cpp src/core/crypto/rsa.cpp; done

for n in ipc openalias order_seal; do grep -E '(Test +#[0-9]+:|tests passed,)' work/$n.log > results/$n.txt; done
exit "$bad"
