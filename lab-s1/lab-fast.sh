set -eo pipefail
gcc -c -O2 -DSQLITE_ENABLE_FTS5 external/sqlite/sqlite3.c -o sqlite3.o
F="-std=c++17 -Wall -Wextra -fPIC -Iexternal/sqlite $(pkg-config --cflags Qt5Core)"; L="sqlite3.o $(pkg-config --libs Qt5Core) -ldl -lpthread"
diff <(grep -o 'CREATE VIRTUAL TABLE mappings[^;]*;' src/daemon/main.cpp) <(grep -o 'CREATE VIRTUAL TABLE mappings[^;]*;' tests/search_query_test.cpp) && echo "table command: same as daemon"
echo "== sanitizers"; g++ $F -g -fsanitize=address,undefined tests/search_query_test.cpp -o sqa $L
for i in $(seq 20); do ASAN_OPTIONS=detect_leaks=1 ./sqa > u.log || { cat u.log; exit 1; }; done; cat u.log; echo "RESULT unit 20/20"
echo "== old vs new"; g++ $F -g -O1 -fsanitize=address,undefined lab-s1/lab-diff.cpp -o da $L
for s in $(seq 10); do ASAN_OPTIONS=detect_leaks=1 ./da $s | grep -v '^TIME'; done; echo "RESULT diff 10/10"
g++ $F -O2 lab-s1/lab-diff.cpp -o d2 $L; for i in 1 2 3; do ./d2 $i | grep '^TIME'; done
echo "== real KeyMapper"
TABLE=$(grep -o '"CREATE VIRTUAL TABLE mappings.*;")' src/daemon/main.cpp | sed 's/)$//')
S=src/core
git submodule update --init --depth 1 external/fmt >/dev/null 2>&1 || git submodule update --init external/fmt
g++ $F -DFMT_HEADER_ONLY -Iexternal/fmt/include -I. -Isrc -DTABLE_SQL="$TABLE" lab-s1/lab-km.cpp $S/protocol/p2p/key_mapper.cpp $S/database/database.cpp $S/database/sqlite3/sqlite3.cpp $S/crypto/sha3.cpp -o km $L -lcrypto
D=/home/$(whoami)/.config/neroshop/datastore
for i in 1 2 3; do rm -rf $D; mkdir -p $D; ./km; done; echo "RESULT keymapper 3/3"
