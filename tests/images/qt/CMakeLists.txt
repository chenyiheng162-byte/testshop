cmake_minimum_required(VERSION 3.16)
project(neroshop_listing_image_test LANGUAGES CXX)

# Configure this directory on its own. No wallet, daemon or graphics hardware needed.
enable_testing()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)
find_package(Qt5 5.15 REQUIRED COMPONENTS Quick Qml Gui)
find_package(OpenSSL REQUIRED COMPONENTS Crypto)
find_package(Threads REQUIRED)
get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." ABSOLUTE)

add_executable(listing_image_test
    listing_image.cpp
    images.qrc
    ${ROOT}/src/gui/image_provider.cpp
    ${ROOT}/src/gui/image_loader.cpp
    ${ROOT}/src/core/crypto/sha3.cpp)
target_compile_definitions(listing_image_test PRIVATE NEROSHOP_USE_QT FMT_HEADER_ONLY)
target_include_directories(listing_image_test PRIVATE ${ROOT}/src
    ${ROOT}/external/fmt/include ${ROOT}/external/json/single_include)
target_link_libraries(listing_image_test PRIVATE
    Qt5::Quick Qt5::Qml OpenSSL::Crypto Threads::Threads)
add_test(NAME listing_image COMMAND listing_image_test)
set_tests_properties(listing_image PROPERTIES TIMEOUT 30)
