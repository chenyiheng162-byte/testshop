# Standalone: not part of the neroshop build. Links against an already built libmonero-cpp.
#   cmake -S tests/escrow_regtest -B build/escrow_regtest && cmake --build build/escrow_regtest
cmake_minimum_required(VERSION 3.16)
project(escrow_regtest CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(MONERO_CPP "${CMAKE_CURRENT_SOURCE_DIR}/../../external/monero-cpp" CACHE PATH "monero-cpp source")
set(MONERO_CPP_LIBRARY "${MONERO_CPP}/build/libmonero-cpp.so" CACHE FILEPATH "built libmonero-cpp")
set(MONERO "${MONERO_CPP}/external/monero-project")
if(NOT EXISTS "${MONERO_CPP_LIBRARY}")
    message(FATAL_ERROR "Build monero-cpp first: ${MONERO_CPP_LIBRARY} is missing")
endif()

find_package(Boost 1.62 REQUIRED COMPONENTS chrono date_time filesystem program_options regex serialization system thread)
find_package(OpenSSL REQUIRED)
find_package(Threads REQUIRED)

add_executable(escrow_regtest escrow_regtest.cpp)
# same definitions as monero-cpp, so that shared structs have the same layout
target_compile_definitions(escrow_regtest PRIVATE BOOST_UUID_DISABLE_ALIGNMENT HAVE_HIDAPI)
target_include_directories(escrow_regtest PRIVATE
    "${MONERO_CPP}/include" "${MONERO_CPP}/src"
    "${MONERO}/contrib/epee/include" "${MONERO}/external" "${MONERO}/external/easylogging++"
    "${MONERO}/external/rapidjson/include" "${MONERO}/src" "${MONERO}/src/wallet" "${MONERO}/src/wallet/api"
    "${MONERO}/src/hardforks" "${MONERO}/src/crypto" "${MONERO}/src/crypto/crypto_ops_builder/include"
    "${MONERO_CPP}/external/libsodium/include/sodium")
target_link_libraries(escrow_regtest PRIVATE "${MONERO_CPP_LIBRARY}"
    Boost::chrono Boost::date_time Boost::filesystem Boost::program_options Boost::regex
    Boost::serialization Boost::system Boost::thread
    OpenSSL::SSL OpenSSL::Crypto Threads::Threads sodium ${CMAKE_DL_LIBS})
