# Offline test of the address per direct order. Standalone so it builds without Monero or Qt:
#   cmake -S tests/direct_payment -B build-direct && cmake --build build-direct && ctest --test-dir build-direct
cmake_minimum_required(VERSION 3.16)
project(neroshop_direct_payment_test CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../..)

find_package(OpenSSL REQUIRED)
find_package(SQLite3 REQUIRED)
find_package(Threads REQUIRED)

enable_testing()
add_executable(direct_payment_test
    direct_payment_test.cpp
    ${ROOT}/src/core/market/direct_payment.cpp
    ${ROOT}/src/core/market/escrow_envelope.cpp
    ${ROOT}/src/core/market/order_seal.cpp
    ${ROOT}/src/core/crypto/rsa.cpp
    ${ROOT}/src/core/crypto/sha3.cpp
    ${ROOT}/src/core/tools/base64.cpp)
target_include_directories(direct_payment_test PRIVATE ${ROOT}/src ${ROOT}/external/json/single_include ${ROOT}/external/fmt/include ${SQLite3_INCLUDE_DIRS})
target_compile_definitions(direct_payment_test PRIVATE FMT_HEADER_ONLY)
target_link_libraries(direct_payment_test PRIVATE OpenSSL::Crypto Threads::Threads ${SQLite3_LIBRARIES})
add_test(NAME direct_payment COMMAND direct_payment_test)
