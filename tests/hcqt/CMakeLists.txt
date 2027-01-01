cmake_minimum_required(VERSION 3.16)
project(hcqt LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)
find_package(Qt5 5.15 REQUIRED COMPONENTS Quick QuickWidgets Widgets Qml Concurrent Test)
find_package(SQLite3 REQUIRED)

get_filename_component(root ../.. ABSOLUTE)
set(gui "${root}/src/gui")
# Keep all method bodies, including SQL, JSON parsing, timers and loader signals.
# Quoted includes search the .cpp directory first. Stage an unchanged copy so
# the four service headers below can be supplied without the wallet dependency.
set(stage "${CMAKE_CURRENT_BINARY_DIR}/stage")
foreach(file gui/listings_model.cpp core/market/category.hpp neroshop_config.hpp)
    configure_file("${root}/src/${file}" "${stage}/${file}" COPYONLY)
endforeach()
foreach(file gui/backend.hpp gui/image_loader.hpp core/database/database.hpp core/tools/logger.hpp)
    configure_file(service_include.in "${stage}/${file}" COPYONLY)
endforeach()

add_executable(hcqt
    tst_catalog.cpp services.cpp
    "${stage}/gui/listings_model.cpp" "${gui}/listings_model.hpp"
    "${gui}/catalog_page_model.hpp" "${gui}/currency_rate_provider.hpp"
    "${gui}/enum_wrapper.hpp" "${gui}/enum_wrapper.cpp" "${root}/qml.qrc")
target_include_directories(hcqt PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}" "${gui}"
    "${root}/external/json/single_include")
target_compile_definitions(hcqt PRIVATE NEROSHOP_USE_QT)
target_link_libraries(hcqt PRIVATE Qt5::Quick Qt5::QuickWidgets Qt5::Widgets Qt5::Qml Qt5::Concurrent Qt5::Test SQLite::SQLite3)
if(SANITIZER)
    target_compile_options(hcqt PRIVATE -fsanitize=${SANITIZER} -fno-omit-frame-pointer -g1 -O1)
    target_link_options(hcqt PRIVATE -fsanitize=${SANITIZER} -no-pie)
endif()
