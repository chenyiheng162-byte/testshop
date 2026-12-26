# Offline escrow tests. Standalone so they build without Monero or Qt:
#   cmake -S tests/escrow -B build-escrow && cmake --build build-escrow && ctest --test-dir build-escrow
cmake_minimum_required(VERSION 3.16)
project(neroshop_escrow_tests CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(ROOT ${CMAKE_CURRENT_SOURCE_DIR}/../..)

find_package(OpenSSL REQUIRED)
find_package(SQLite3 REQUIRED)
find_package(Threads REQUIRED)

enable_testing()
add_executable(escrow_orders_test
    orders_test.cpp
    ${ROOT}/src/core/market/escrow_controller.cpp
    ${ROOT}/src/core/market/escrow_envelope.cpp
    ${ROOT}/src/core/market/escrow_worker.cpp
    ${ROOT}/src/core/crypto/rsa.cpp
    ${ROOT}/src/core/tools/base64.cpp)
target_include_directories(escrow_orders_test PRIVATE ${ROOT}/src ${ROOT}/external/json/single_include ${ROOT}/external/fmt/include ${SQLite3_INCLUDE_DIRS})
target_compile_definitions(escrow_orders_test PRIVATE FMT_HEADER_ONLY)
target_link_libraries(escrow_orders_test PRIVATE OpenSSL::Crypto Threads::Threads ${SQLite3_LIBRARIES})
add_test(NAME escrow_orders COMMAND escrow_orders_test WORKING_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR})
