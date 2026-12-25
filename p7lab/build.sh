#!/bin/bash
# build.sh REF OUT   LAB ONLY: node, routing table, key mapper and Tor files with a stubbed wallet; HB, CORES, BUCKET and X change constants or flags
set -eo pipefail; L=$(cd "$(dirname "$0")"&&pwd); O=$PWD/$2; R=$O/tree; mkdir -p $R $R/pb; git archive $1 src proto external/json external/fmt external/sqlite external/stduuid external/subprocess.h | tar x -C $R
c=$R/src/neroshop_config.hpp; sed -i 's/P2P_DEFAULT_PORT = 50881/P2P_DEFAULT_PORT = 41000/; s/HEARTBEAT_INTERVAL{300}/HEARTBEAT_INTERVAL{'${HB:-40}'}/; s/NODES_PER_BUCKET        = 20/NODES_PER_BUCKET        = '${BUCKET:-20}'/; s#return "/home/" + neroshop::device::get_user() + "/.config/neroshop";#return "~/Library/Preferences/neroshop";#' $c; grep -q 41000 $c; grep -q '~/Lib' $c
sed -i 's/start_port + 7;/start_port + 40;/' $R/src/core/network/socks5_client.cpp; sed -i "s/std::thread::hardware_concurrency()/${CORES:-4}/" $R/src/core/protocol/p2p/node.cpp
protoc -I$R/proto --cpp_out=$R/pb $R/proto/message.proto; E=$R/external
F="-std=c++17 -O1 -g -w -pthread -DFMT_HEADER_ONLY -DNEROSHOP_USE_PROTOBUF $X -include csignal -include cerrno -include netinet/in.h -include arpa/inet.h -include unistd.h -include fcntl.h -include poll.h -include random -include cstring -I$R/pb -I$R/src -I$R/proto -I$L/shim -I$E/json/single_include -I$E/fmt/include -I$E/subprocess.h -I$E/sqlite -I$E/stduuid/include"; C=$R/src/core
gcc -O2 -DSQLITE_ENABLE_FTS5 -DSQLITE_THREADSAFE=1 $X -c $E/sqlite/sqlite3.c -o $O/sq.o &
for f in $R/pb/message.pb.cc $C/protocol/p2p/{node,routing_table,key_mapper}.cpp $C/protocol/rpc/protobuf.cpp $C/network/{sam_client,socks5_client,tor_manager}.cpp $C/crypto/sha3.cpp $C/database/database.cpp $C/database/sqlite3/sqlite3.cpp $C/tools/base64.cpp $L/daemon.cpp; do while [ $(jobs -r | wc -l) -ge 4 ]; do wait -n; done; g++ $F -c $f -o $O/$(basename $f).o & done; wait
g++ $X -pthread $O/*.o -lprotobuf -lssl -lcrypto -ldl -o $O/labd
