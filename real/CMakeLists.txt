# cmake -S real -B out -D NS=<tree with the change> -D OLD_NS=<main> -D MONERO_CPP_LIBRARY=<libmonero-cpp.so>
cmake_minimum_required(VERSION 3.16)
project(real CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
find_package(Qt5 REQUIRED COMPONENTS Core Gui Qml Quick)
find_package(Boost REQUIRED COMPONENTS chrono date_time filesystem program_options regex serialization system thread)
find_package(Threads REQUIRED)
find_package(OpenSSL REQUIRED)
set(MONERO_CPP "${NS}/external/monero-cpp")
set(MONERO "${MONERO_CPP}/external/monero-project")
foreach(which new old)
    if(which STREQUAL new)
        set(tree "${NS}")
    else()
        set(tree "${OLD_NS}")
    endif()
    set(src "${CMAKE_BINARY_DIR}/src-${which}")
    file(COPY shim/ DESTINATION "${src}")
    file(COPY "${tree}/src/gui/wallet_manager.cpp" "${tree}/src/gui/wallet_manager.hpp" DESTINATION "${src}/gui")
    add_executable(real_${which} real.cpp "${src}/gui/wallet_manager.cpp" "${src}/gui/wallet_manager.hpp")
    target_compile_definitions(real_${which} PRIVATE NEROSHOP_USE_QT BOOST_UUID_DISABLE_ALIGNMENT HAVE_HIDAPI)
    target_include_directories(real_${which} PRIVATE "${src}" "${MONERO_CPP}/src"
        "${MONERO}/contrib/epee/include" "${MONERO}/external" "${MONERO}/external/easylogging++"
        "${MONERO}/external/rapidjson/include" "${MONERO}/src" "${MONERO}/src/wallet" "${MONERO}/src/wallet/api"
        "${MONERO}/src/hardforks" "${MONERO}/src/crypto" "${MONERO}/src/crypto/crypto_ops_builder/include"
        "${MONERO_CPP}/external/libsodium/include/sodium")
    target_link_libraries(real_${which} PRIVATE "${MONERO_CPP_LIBRARY}" Qt5::Core Qt5::Gui Qt5::Qml Qt5::Quick
        Boost::chrono Boost::date_time Boost::filesystem Boost::program_options Boost::regex
        Boost::serialization Boost::system Boost::thread OpenSSL::SSL OpenSSL::Crypto Threads::Threads sodium ${CMAKE_DL_LIBS})
endforeach()
target_compile_definitions(real_old PRIVATE OLD)
