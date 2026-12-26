find_package(Qt5 5.15 REQUIRED COMPONENTS Core LinguistTools)
set(catalogs neroshop_zh_CN.ts neroshop_ja_JP.ts)

# Refresh tracked sources only on request, never during a normal build.
add_custom_target(update_translations
    COMMAND Qt5::lupdate ../qml ../src/gui -locations none -no-obsolete -ts ${catalogs}
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    VERBATIM)

set(qm_files)
foreach(ts IN LISTS catalogs)
    get_filename_component(name "${ts}" NAME_WE)
    set(qm "${CMAKE_CURRENT_BINARY_DIR}/${name}.qm")
    add_custom_command(OUTPUT "${qm}"
        COMMAND Qt5::lrelease -nounfinished "${CMAKE_CURRENT_SOURCE_DIR}/${ts}" -qm "${qm}"
        DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/${ts}"
        VERBATIM)
    list(APPEND qm_files "${qm}")
endforeach()

# The resource paths are relative to the generated .qm files. Run rcc after
# lrelease, including on a clean parallel build where the files don't exist yet.
set(qrc "${CMAKE_CURRENT_BINARY_DIR}/neroshop_languages.qrc")
if(NOT CMAKE_CURRENT_SOURCE_DIR STREQUAL CMAKE_CURRENT_BINARY_DIR)
    configure_file(neroshop_languages.qrc "${qrc}" COPYONLY)
endif()
add_custom_command(OUTPUT qrc_neroshop_languages.cpp
    COMMAND Qt5::rcc -name neroshop_languages -o qrc_neroshop_languages.cpp "${qrc}"
    DEPENDS "${qrc}" ${qm_files}
    VERBATIM)

add_library(neroshop_translations OBJECT
    ../src/gui/language_manager.hpp
    ../src/gui/language_manager.cpp
    qrc_neroshop_languages.cpp)
set_target_properties(neroshop_translations PROPERTIES AUTOMOC ON)
target_link_libraries(neroshop_translations PUBLIC Qt5::Core)
target_include_directories(neroshop_translations PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/../src/gui")
