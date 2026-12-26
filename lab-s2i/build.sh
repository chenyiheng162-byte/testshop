#!/bin/bash
# LAB ONLY. build.sh NAME PORT patches...   main 9192c13 + patches; P2P port PORT, IPC port PORT-101, relative data folder
set -eo pipefail
L=$(cd "$(dirname "$0")" && pwd); NS=$(dirname "$L"); E=$NS/external; O=$L/out-$1; PORT=$2; shift 2; mkdir -p "$O"; R=$O/tree; rm -rf "$R"; mkdir -p "$R"
git -C "$NS" archive origin/nf/y1-main src proto qml | tar x -C "$R"; for p in "$@"; do (cd "$R" && patch -p1 -s < "$L/$p"); done
P=$R/build/pb; mkdir -p "$P"; protoc -I"$R/proto" --cpp_out="$P" "$R/proto/message.proto"; C=$R/src/core; H=$R/src/neroshop_config.hpp
sed -i 's/NEROSHOP_P2P_DEFAULT_PORT = 50881/NEROSHOP_P2P_DEFAULT_PORT = '$PORT/';s/IPC_DEFAULT_PORT = 50880/IPC_DEFAULT_PORT = '$((PORT-101))/';s#"/home/" + neroshop::device::get_user() + "/.config/neroshop"#"~/Library/Preferences/neroshop"#' "$H"; grep -q " $PORT" "$H"; grep -q "return \"~/Library/Preferences/neroshop\"; // or \"/etc" "$H"
if [ -n "$FASTLOST" ]; then sed -i "s/std::chrono::minutes(1 << /std::chrono::seconds(1 << /" "$C/protocol/p2p/node.cpp"; sed -i "s/MAX_FAILED_GETS         = 10/MAX_FAILED_GETS         = 5/" "$H"; fi
F="-std=c++17 -O1 -g -w -DNEROSHOP_USE_PROTOBUF -DNEROSHOP_USE_SYSTEM_SOCKETS -include csignal -include cerrno -include netinet/in.h -include arpa/inet.h -include unistd.h -include fcntl.h -include poll.h -include random -include netdb.h -include sys/socket.h -include sys/time.h -I$P -I$R/src -I$R/proto -I$L/shim -I$E/json/single_include -I$E/fmt/include -I$E/subprocess.h -I$E/sqlite -I$E/stduuid/include"
[ -f "$L/sqlite3.o" ] || { gcc -O1 -DSQLITE_ENABLE_FTS5 -DSQLITE_THREADSAFE=1 -c "$E/sqlite/sqlite3.c" -o "$L/sqlite3.o"; g++ $F -c "$E/fmt/src/format.cc" -o "$L/fmt.o"; }
for f in "$P/message.pb.cc" $C/protocol/p2p/{node,routing_table,key_mapper}.cpp $C/protocol/rpc/protobuf.cpp $C/network/{sam_client,socks5_client,tor_manager}.cpp $C/crypto/sha3.cpp $C/protocol/transport/{client,server}.cpp $C/database/database.cpp $C/database/sqlite3/sqlite3.cpp $C/tools/base64.cpp "$L/daemon.cpp"; do echo "g++ $F -c $f -o $O/$(basename "$f").o"; done | xargs -P4 -I{} sh -c '{}'
LIBS="$L/sqlite3.o $L/fmt.o -lprotobuf -lssl -lcrypto -lpthread -ldl"; g++ "$O"/*.o $LIBS -o "$O/labd"; mkdir -p "$O/g"
g++ $F -DNEROSHOP_BUILD_GUI -c $C/database/database.cpp -o "$O/g/database.o"; g++ $F -c "$L/guisim.cpp" -o "$O/g/guisim.o"; g++ $F -c "$L/big.cpp" -o "$O/g/big.o"
g++ "$O"/g/{database,guisim}.o "$O"/{sha3.cpp,client.cpp,sqlite3.cpp,message.pb.cc}.o $LIBS -o "$O/guisim"; g++ "$O"/g/big.o "$O"/{client.cpp,message.pb.cc}.o $LIBS -o "$O/big"
if [ -f "$C/protocol/transport/client.hpp" ] && grep -q turn_mutex "$C/protocol/transport/client.hpp"; then g++ $F -fsanitize=thread "$L/turns.cpp" "$C/protocol/transport/client.cpp" "$P/message.pb.cc" "$L/fmt.o" -lprotobuf -lpthread -o "$O/turns"; fi
echo "built $(basename $O)"
