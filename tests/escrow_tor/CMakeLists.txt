# Whole escrow orders over the real Tor network, see README.md. Standalone, not part of the neroshop build.
# Links against an already built shared libmonero-cpp. build/pb/message.pb.* has to exist.
cmake_minimum_required(VERSION 3.16)
project(neroshop_escrow_tor C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../..")
set(CORE "${ROOT}/src/core")
set(MONERO_CPP "${ROOT}/external/monero-cpp" CACHE PATH "monero-cpp source")
set(MONERO_CPP_LIBRARY "${MONERO_CPP}/build/libmonero-cpp.so" CACHE FILEPATH "built libmonero-cpp")
set(MONERO "${MONERO_CPP}/external/monero-project")

find_package(Boost 1.62 REQUIRED COMPONENTS chrono date_time filesystem program_options regex serialization system thread)
find_package(Threads REQUIRED)
find_package(OpenSSL REQUIRED)
find_package(SQLite3 REQUIRED)
find_package(Protobuf REQUIRED)

add_library(lab_common STATIC "${ROOT}/build/pb/message.pb.cc" "${CORE}/protocol/transport/client.cpp"
    "${CORE}/crypto/rsa.cpp" "${CORE}/crypto/sha256.cpp" "${CORE}/crypto/sha3.cpp" "${CORE}/tools/base64.cpp"
    "${CORE}/tools/timestamp.cpp" "${CORE}/market/order_seal.cpp")
target_compile_options(lab_common PUBLIC -O1 -w -ffunction-sections -fdata-sections)
# same definitions as monero-cpp, so that shared structs have the same layout
target_compile_definitions(lab_common PUBLIC BOOST_UUID_DISABLE_ALIGNMENT HAVE_HIDAPI FMT_HEADER_ONLY
    NEROSHOP_USE_PROTOBUF NEROSHOP_USE_SYSTEM_SOCKETS)
target_include_directories(lab_common PUBLIC "${ROOT}/src"
    "${ROOT}/external/json/single_include" "${ROOT}/external/fmt/include" "${ROOT}/external/cxxopts/include" "${ROOT}/external/subprocess.h" "${ROOT}/external/lua/src"
    "${MONERO_CPP}/include" "${MONERO_CPP}/src"
    "${MONERO}/contrib/epee/include" "${MONERO}/external" "${MONERO}/external/easylogging++"
    "${MONERO}/external/rapidjson/include" "${MONERO}/src" "${MONERO}/src/wallet" "${MONERO}/src/wallet/api"
    "${MONERO}/src/hardforks" "${MONERO}/src/crypto" "${MONERO}/src/crypto/crypto_ops_builder/include"
    "${MONERO_CPP}/external/libsodium/include/sodium")
target_link_libraries(lab_common PUBLIC "${MONERO_CPP_LIBRARY}"
    Boost::chrono Boost::date_time Boost::filesystem Boost::program_options Boost::regex
    Boost::serialization Boost::system Boost::thread
    SQLite::SQLite3 protobuf::libprotobuf OpenSSL::SSL OpenSSL::Crypto Threads::Threads sodium ${CMAKE_DL_LIBS} -Wl,--gc-sections)

# The daemon, with the same source files as in the main CMakeLists.txt
add_executable(neroshopd "${ROOT}/src/daemon/main.cpp"
    "${CORE}/database/database.cpp" "${CORE}/database/sqlite3/sqlite3.cpp"
    "${CORE}/network/sam_client.cpp" "${CORE}/network/socks5_client.cpp" "${CORE}/network/tor_manager.cpp"
    "${CORE}/protocol/p2p/file_piece_hasher.cpp" "${CORE}/protocol/p2p/key_mapper.cpp" "${CORE}/protocol/p2p/node.cpp"
    "${CORE}/protocol/p2p/routing_table.cpp" "${CORE}/protocol/rpc/json_rpc.cpp" "${CORE}/protocol/rpc/msgpack.cpp"
    "${CORE}/protocol/rpc/protobuf.cpp" "${CORE}/protocol/transport/server.cpp")
target_link_libraries(neroshopd PRIVATE lab_common)

# One person: everything the GUI does for escrow, without Qt. escrow_dht.cpp also has parts that need the
# whole User class; nothing here uses them, so the linker drops them (--gc-sections).
add_executable(escrow_tor_party party.cpp "${ROOT}/src/gui/escrow_dht.cpp"
    "${CORE}/market/escrow_controller.cpp" "${CORE}/market/escrow_envelope.cpp" "${CORE}/market/escrow_session.cpp"
    "${CORE}/market/escrow_session_adapter.cpp" "${CORE}/market/escrow_session_factory.cpp" "${CORE}/market/escrow_worker.cpp"
    "${CORE}/wallet/monero/multisig_file.cpp" "${CORE}/wallet/monero/multisig_wallet.cpp")
target_link_libraries(escrow_tor_party PRIVATE lab_common)

# Does connecting again help when a Tor circuit is stuck
foreach(name stuck_circuit_test connect)
    add_executable(${name} ${name}.cpp "${CORE}/network/socks5_client.cpp" "${CORE}/network/tor_manager.cpp")
    target_link_libraries(${name} PRIVATE lab_common)
endforeach()
