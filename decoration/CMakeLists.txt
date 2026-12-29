# BugOS's own KWin window decoration (org.bugos.decoration): the 38 px title bar of the design canvas (step 2) for
# every window KWin draws a frame around, and only the shadow, outline and rounded corners for BugOS apps that draw
# their own bar (/usr/share/bugos/own-title-bar). Built in the 'decoration' stage of the Containerfile against exactly
# the KDecoration of the base image. See docs/STANDALONE.md.
cmake_minimum_required(VERSION 3.16)
project(bugos-decoration LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.6 REQUIRED COMPONENTS Core Gui DBus)
find_package(KDecoration3 REQUIRED)
find_package(KF6CoreAddons REQUIRED)

# The painting, colours and the own-title-bar list: plain Qt, so the test can use them without KWin.
add_library(bugosdecocore STATIC
    src/painter.cpp
    src/palette.cpp
    src/ownbar.cpp
)
set_target_properties(bugosdecocore PROPERTIES POSITION_INDEPENDENT_CODE ON AUTOMOC OFF)
target_include_directories(bugosdecocore PUBLIC src)
target_link_libraries(bugosdecocore PUBLIC Qt6::Core Qt6::Gui)
target_compile_options(bugosdecocore PRIVATE -Wall -Wextra)

add_library(bugosdecoration MODULE
    src/decoration.cpp
    src/button.cpp
)
set_target_properties(bugosdecoration PROPERTIES OUTPUT_NAME org.bugos.decoration PREFIX "")
target_link_libraries(bugosdecoration PRIVATE bugosdecocore KDecoration3::KDecoration KF6::CoreAddons Qt6::Gui Qt6::DBus)
target_compile_options(bugosdecoration PRIVATE -Wall -Wextra)
# Every symbol must resolve when KWin loads the plugin (build_files/style.sh checks it again with ldd -r).
target_link_options(bugosdecoration PRIVATE -Wl,--no-undefined)

# Where KWin looks for decorations: <qt plugins>/org.kde.kdecoration3 (the same directory as Breeze and Aurorae).
if(NOT BUGOS_PLUGIN_DIR)
    get_target_property(_qmake Qt6::qmake IMPORTED_LOCATION)
    if(_qmake)
        execute_process(COMMAND ${_qmake} -query QT_INSTALL_PLUGINS OUTPUT_VARIABLE _plugins OUTPUT_STRIP_TRAILING_WHITESPACE)
    endif()
    if(NOT _plugins)
        set(_plugins "${CMAKE_INSTALL_PREFIX}/lib64/qt6/plugins")
    endif()
    set(BUGOS_PLUGIN_DIR "${_plugins}/org.kde.kdecoration3")
endif()
install(TARGETS bugosdecoration LIBRARY DESTINATION ${BUGOS_PLUGIN_DIR})

# The tests (CI and by hand, not in BugOS itself): -DBUGOS_TESTS=ON, then
#   QT_QPA_PLATFORM=offscreen ./decoration-test
#   QT_QPA_PLATFORM=offscreen ./decoration-preview ./org.bugos.decoration.so <repo>/system_files/usr/share/color-schemes <out dir>
# decoration-test checks the painting and the rules; decoration-preview loads the built plugin through KDecoration's
# bridge the way KWin does, drives it (hover, click, maximize, tile, colour scheme switch) and writes screenshots.
option(BUGOS_TESTS "Build the tests" OFF)
if(BUGOS_TESTS)
    find_package(Qt6 REQUIRED COMPONENTS Test)
    set(_fonts "${CMAKE_CURRENT_SOURCE_DIR}/../system_files/usr/share/fonts/bugos")
    add_executable(decoration-test test/decoration_test.cpp)
    set_target_properties(decoration-test PROPERTIES AUTOMOC ON)
    target_compile_definitions(decoration-test PRIVATE BUGOS_FONTS="${_fonts}")
    target_link_libraries(decoration-test PRIVATE bugosdecocore Qt6::Test Qt6::Gui)

    add_executable(decoration-preview test/preview.cpp)
    target_compile_definitions(decoration-preview PRIVATE BUGOS_FONTS="${_fonts}")
    target_link_libraries(decoration-preview PRIVATE bugosdecocore KDecoration3::KDecoration KDecoration3::KDecoration3Private KF6::CoreAddons Qt6::Gui)
    add_dependencies(decoration-preview bugosdecoration)
endif()
