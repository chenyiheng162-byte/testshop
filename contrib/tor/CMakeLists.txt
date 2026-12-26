cmake_minimum_required(VERSION 3.16)
# Also buildable on its own, without Qt or the Monero submodule.
if(CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_SOURCE_DIR)
    project(neroshop_tor_bundle LANGUAGES NONE)
endif()
if(CMAKE_CROSSCOMPILING OR NOT CMAKE_SYSTEM_NAME STREQUAL "Linux"
        OR NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|amd64|AMD64)$")
    message(FATAL_ERROR "The Tor bundle requires native x86-64 Linux")
endif()

set(musl_notice "$ENV{MUSL_COPYRIGHT}")
if(NOT musl_notice)
    set(musl_notice "/usr/share/doc/musl/copyright")
elseif(NOT IS_ABSOLUTE "${musl_notice}")
    message(FATAL_ERROR "Set MUSL_COPYRIGHT to an absolute path")
endif()
set(pins_file "${CMAKE_CURRENT_SOURCE_DIR}/pins.env")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${pins_file}")
file(STRINGS "${pins_file}" recorded REGEX "^[A-Z0-9_]+_SHA256=")
foreach(line IN LISTS recorded)
    string(REGEX MATCH "^[A-Z0-9_]+" name "${line}")
    if(NOT DEFINED ENV{${name}})
        string(REGEX REPLACE "^[^=]*=" "" value "${line}")
        set(ENV{${name}} "${value}")
    endif()
endforeach()
set(pins)
foreach(name OPENSSL_SHA256 LIBEVENT_SHA256 ZLIB_SHA256 TOR_SHA256)
    string(LENGTH "$ENV{${name}}" length)
    if(NOT length EQUAL 64 OR NOT "$ENV{${name}}" MATCHES "^[0-9a-f]+$")
        message(FATAL_ERROR "Export a reviewed lowercase ${name} before configuring the Tor bundle")
    endif()
    list(APPEND pins "${name}=$ENV{${name}}")
endforeach()
# A changed pin selects a fresh build even with Unix Makefiles.
string(SHA256 recipe "${pins};${musl_notice}")
set(bundle "${CMAKE_CURRENT_BINARY_DIR}/bundle-${recipe}")
set(script "${CMAKE_CURRENT_SOURCE_DIR}/build.sh")
add_custom_command(
    OUTPUT "${bundle}/tor" "${bundle}/sources.sha256"
           "${bundle}/licenses/openssl" "${bundle}/licenses/libevent"
           "${bundle}/licenses/zlib" "${bundle}/licenses/tor" "${bundle}/licenses/musl"
    COMMAND "${CMAKE_COMMAND}" -E env ${pins} "MUSL_COPYRIGHT=${musl_notice}" bash "${script}" "${bundle}"
    DEPENDS "${script}" "${pins_file}" "${CMAKE_CURRENT_LIST_FILE}" "${musl_notice}"
    COMMENT "Verify sources and build the static Linux Tor bundle"
    VERBATIM)

set(runtime "${CMAKE_BINARY_DIR}")
if(CMAKE_RUNTIME_OUTPUT_DIRECTORY)
    set(runtime "${CMAKE_RUNTIME_OUTPUT_DIRECTORY}")
endif()
get_property(multi_config GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG)
if(multi_config AND NOT runtime MATCHES "\\$<")
    string(APPEND runtime "/$<CONFIG>")
endif()
add_custom_target(neroshop_tor ALL
    DEPENDS "${bundle}/tor"
    COMMAND "${CMAKE_COMMAND}" -E copy_directory "${bundle}" "${runtime}/tor"
    WORKING_DIRECTORY "${CMAKE_BINARY_DIR}"
    VERBATIM)
install(PROGRAMS "${bundle}/tor" DESTINATION bin/tor COMPONENT Tor)
install(FILES "${bundle}/sources.sha256" DESTINATION bin/tor COMPONENT Tor)
install(DIRECTORY "${bundle}/licenses" DESTINATION bin/tor COMPONENT Tor)
