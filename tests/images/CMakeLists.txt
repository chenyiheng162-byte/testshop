cmake_minimum_required(VERSION 3.16)
project(neroshop_image_tests LANGUAGES CXX)

# Configure this directory directly. No wallet or daemon build is needed.
enable_testing()
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
find_package(OpenSSL REQUIRED COMPONENTS Crypto)
find_package(Threads REQUIRED)
get_filename_component(ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)

add_library(image_protocol STATIC
    ${ROOT}/src/core/crypto/sha3.cpp
    ${ROOT}/src/core/protocol/p2p/image_protocol.cpp)
target_compile_definitions(image_protocol PUBLIC FMT_HEADER_ONLY)
target_include_directories(image_protocol PUBLIC
    ${ROOT}/src ${ROOT}/external/json/single_include ${ROOT}/external/fmt/include)
target_link_libraries(image_protocol PUBLIC OpenSSL::Crypto Threads::Threads)

add_executable(protocol_test ../image_protocol.cpp)
target_link_libraries(protocol_test PRIVATE image_protocol)
add_test(NAME protocol COMMAND protocol_test)

option(IMAGE_TEST_QT "Build the offscreen Qt model and provider tests" OFF)
if(IMAGE_TEST_QT)
    find_package(SQLite3 REQUIRED)
    find_package(Qt5 5.15 REQUIRED COMPONENTS Quick Qml Gui)
    target_compile_definitions(image_protocol PUBLIC NEROSHOP_USE_QT)
    target_link_libraries(image_protocol PUBLIC Qt5::Gui)
    add_executable(provider_test ../image_provider_qt.cpp
        ${ROOT}/src/gui/image_loader.cpp
        ${ROOT}/src/gui/image_provider.cpp)
    target_link_libraries(provider_test PRIVATE image_protocol Qt5::Quick Qt5::Qml)
    add_test(NAME provider COMMAND provider_test)
    qt5_add_resources(placeholder_res placeholder.qrc)
    add_executable(placeholder_test ../image_placeholder_qt.cpp ${placeholder_res})
    target_compile_definitions(placeholder_test PRIVATE LISTING_IMAGE="${ROOT}/qml/components/ListingImage.qml")
    target_link_libraries(placeholder_test PRIVATE Qt5::Quick)
    add_test(NAME placeholder COMMAND placeholder_test)
    add_executable(model_test ../image_model_qt.cpp
        ${ROOT}/src/core/network/image_stream.cpp
        ${ROOT}/src/gui/image_loader.cpp
        ${ROOT}/src/gui/image_model.cpp
        ${ROOT}/src/gui/image_service.cpp)
    target_link_libraries(model_test PRIVATE image_protocol SQLite::SQLite3)
    add_test(NAME model COMMAND model_test)
endif()
