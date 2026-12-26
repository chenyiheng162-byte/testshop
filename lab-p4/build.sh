#!/bin/bash
# LAB ONLY. build.sh REF NAME PORT : node.cpp daemons of git ref REF, P2P port PORT, simulated Tor
set -eo pipefail
L=$(cd "$(dirname "$0")" && pwd); NS=$(dirname "$L"); E=$NS/external; O=$L/out-$2; PORT=$3; mkdir -p "$O"; R=$O/tree; rm -rf "$R"; mkdir -p "$R"
git -C "$NS" archive "$1" src proto | tar x -C "$R"
H=$R/src/neroshop_config.hpp
sed -i "s/NEROSHOP_P2P_DEFAULT_PORT = 50881/NEROSHOP_P2P_DEFAULT_PORT = $PORT/;s#\"/home/\" + neroshop::device::get_user() + \"/.config/neroshop\"#\"~/Library/Preferences/neroshop\"#" "$H"
grep -q " $PORT" "$H"; grep -q 'return "~/Library/Preferences/neroshop"' "$H"
P=$R/build/pb; mkdir -p "$P"; protoc -I"$R/proto" --cpp_out="$P" "$R/proto/message.proto"; C=$R/src/core
F="-std=c++17 -O1 -w -DNEROSHOP_USE_PROTOBUF -DNEROSHOP_USE_SYSTEM_SOCKETS -include csignal -include cerrno -include netinet/in.h -include arpa/inet.h -include unistd.h -include fcntl.h -include poll.h -include random -include netdb.h -include sys/socket.h -include sys/time.h -I$P -I$R/src -I$R/proto -I$L/shim -I$E/json/single_include -I$E/fmt/include -I$E/subprocess.h -I$E/sqlite -I$E/stduuid/include"
[ -f "$L/sqlite3.o" ] || { gcc -O1 -DSQLITE_ENABLE_FTS5 -DSQLITE_THREADSAFE=1 -c "$E/sqlite/sqlite3.c" -o "$L/sqlite3.o"; g++ $F -c "$E/fmt/src/format.cc" -o "$L/fmt.o"; }
for f in "$P/message.pb.cc" $C/protocol/p2p/{node,routing_table,key_mapper}.cpp $C/protocol/rpc/protobuf.cpp $C/network/{sam_client,socks5_client,tor_manager}.cpp $C/crypto/sha3.cpp $C/database/database.cpp $C/database/sqlite3/sqlite3.cpp $C/tools/base64.cpp "$L/daemon.cpp"; do echo "g++ $F -c $f -o $O/$(basename "$f").o"; done | xargs -P4 -I{} sh -c '{}'
g++ "$O"/*.o "$L/sqlite3.o" "$L/fmt.o" -lprotobuf -lssl -lcrypto -lpthread -ldl -o "$O/labd"; echo "built $2"
