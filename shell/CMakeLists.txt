# bugos-shell: de eigen schil van BugOS (zie docs/STANDALONE.md). Wordt gebouwd in de bouwstap van het Containerfile.
cmake_minimum_required(VERSION 3.16)
project(bugos-shell LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.4 REQUIRED COMPONENTS Core Gui Qml Quick DBus Network)

add_executable(bugos-shell
    src/main.cpp
    src/activation.cpp
    src/opdracht.cpp
    src/meldingen.cpp
    src/meldingregels.cpp
    src/notificationsound.cpp
    src/kdebestand.cpp
    src/plaatjes.cpp
    src/picturereader.cpp
    src/portaal.cpp
    src/schermkeuze.cpp
    src/schil.cpp
    src/outputorder.cpp
    src/clipboard.cpp
    src/fileclipboard.cpp
    src/drives.cpp
    src/desktopfiles.cpp
    src/instellingen.cpp
    src/systeemvak.cpp
    src/themeicons.cpp
    src/osd.cpp
    src/appstarts.cpp
    src/launcherentries.cpp
    src/gamepads.cpp
    src/kdeglobaal.cpp
)
target_link_libraries(bugos-shell PRIVATE Qt6::Core Qt6::Gui Qt6::Qml Qt6::Quick Qt6::DBus Qt6::Network)

# layer-shell-qt (van KDE, in Kinoite): de taakbalk onderaan met gereserveerde ruimte, menu's erboven. Zonder (een
# test op een andere computer) bouwt de schil ook, met gewone vensters.
find_package(LayerShellQt CONFIG QUIET)
if(LayerShellQt_FOUND)
    target_link_libraries(bugos-shell PRIVATE LayerShellQt::Interface)
    target_compile_definitions(bugos-shell PRIVATE BUGOS_LAYERSHELL)
    # Vanaf 6.6 kan een laag vast aan een scherm (Window::setScreen): de taakbalk van elk scherm blijft op dat scherm.
    if(LayerShellQt_VERSION VERSION_GREATER_EQUAL 6.6)
        target_compile_definitions(bugos-shell PRIVATE BUGOS_LAYERSHELL_SCHERM)
    endif()
    message(STATUS "bugos-shell: met layer-shell ${LayerShellQt_VERSION}")
elseif(BUGOS_LAYERSHELL_VERPLICHT)
    message(FATAL_ERROR "bugos-shell: layer-shell-qt niet gevonden (layer-shell-qt-devel)")
endif()
# KF6 WindowSystem (optional): KWin's blur behind the glass taskbar (Schil::vervaag), and the start tokens that bring an
# open window to the front (Activation). Without it the bar is translucent without blur, and an open window stays behind.
find_package(KF6WindowSystem CONFIG QUIET)
if(KF6WindowSystem_FOUND)
    target_link_libraries(bugos-shell PRIVATE KF6::WindowSystem)
    target_compile_definitions(bugos-shell PRIVATE BUGOS_BLUR)
    message(STATUS "bugos-shell: with blur (KF6 WindowSystem ${KF6WindowSystem_VERSION})")
    if(KF6WindowSystem_VERSION VERSION_GREATER_EQUAL 6.19)
        target_compile_definitions(bugos-shell PRIVATE BUGOS_ACTIVATION)
        message(STATUS "bugos-shell: with start tokens")
    endif()
endif()
install(TARGETS bugos-shell RUNTIME DESTINATION bin)

# De test van het systeemvak (tools/test_shell_dbus.sh): alleen met -DBUGOS_TESTS=ON, niet in BugOS zelf.
option(BUGOS_TESTS "Testprogramma's bouwen" OFF)
if(BUGOS_TESTS)
    # A drive that does not answer, also for a program that is started with it (LD_PRELOAD).
    add_library(silentdrive SHARED test/silentdrive.cpp)
    target_link_libraries(silentdrive PRIVATE ${CMAKE_DL_LIBS})
    # An icon theme, for the shell on a computer without KDE.
    add_library(icontheme SHARED test/icontheme.cpp)
    target_link_libraries(icontheme PRIVATE Qt6::Core Qt6::Gui)
    # The icons that apps bring into the icon theme: whose is it, and which file.
    add_executable(themeicons-test test/themeicons_test.cpp src/themeicons.cpp src/kdebestand.cpp src/plaatjes.cpp src/picturereader.cpp
        src/drives.cpp)
    target_link_libraries(themeicons-test PRIVATE silentdrive Qt6::Core Qt6::Gui)
    add_executable(systeemvak-test test/systeemvak_test.cpp src/systeemvak.cpp src/activation.cpp src/drives.cpp src/themeicons.cpp
        src/kdebestand.cpp src/plaatjes.cpp src/picturereader.cpp)
    target_link_libraries(systeemvak-test PRIVATE silentdrive Qt6::Core Qt6::Gui Qt6::Quick Qt6::DBus)
    # Een nagemaakte kglobalaccel: meldt de schil de Windows-toets aan, en opent hij dan het startmenu?
    add_executable(kglobalaccel-nep test/kglobalaccel_nep.cpp)
    target_link_libraries(kglobalaccel-nep PRIVATE Qt6::Core Qt6::DBus)
    # De meldingen: het meldingenportaal (Flatpak-apps), knoppen, pictogrammen, jouw keuze per app, even stil.
    add_executable(meldingen-test test/meldingen_test.cpp src/meldingen.cpp src/meldingregels.cpp
        src/notificationsound.cpp src/kdebestand.cpp src/plaatjes.cpp src/picturereader.cpp src/portaal.cpp src/activation.cpp
        src/opdracht.cpp src/osd.cpp src/drives.cpp src/themeicons.cpp)
    target_link_libraries(meldingen-test PRIVATE silentdrive Qt6::Core Qt6::Gui Qt6::DBus)
    # Opening a program for the user: it gets the start token of the click.
    add_executable(opdracht-test test/opdracht_test.cpp src/opdracht.cpp src/activation.cpp)
    target_link_libraries(opdracht-test PRIVATE Qt6::Core Qt6::Gui)
    # Which monitor is the main one, from a stand-in compositor.
    add_executable(outputorder-test test/outputorder_test.cpp src/outputorder.cpp)
    target_link_libraries(outputorder-test PRIVATE Qt6::Core Qt6::Network)
    # What you copied stays when its app closes, from the same kind of stand-in.
    add_executable(clipboard-test test/clipboard_test.cpp src/clipboard.cpp src/fileclipboard.cpp src/plaatjes.cpp src/picturereader.cpp src/drives.cpp)
    target_link_libraries(clipboard-test PRIVATE Qt6::Core Qt6::Gui)
    # The wallpaper choice: light, dark and true black (the black Dot only for BugOS's own wallpaper).
    add_executable(instellingen-test test/instellingen_test.cpp src/instellingen.cpp src/kdebestand.cpp src/plaatjes.cpp
        src/picturereader.cpp src/drives.cpp)
    target_link_libraries(instellingen-test PRIVATE silentdrive Qt6::Core Qt6::Gui)
    # What is in the desktop folder, also with a drive that does not answer.
    add_executable(desktopfiles-test test/desktopfiles_test.cpp src/desktopfiles.cpp src/drives.cpp src/kdebestand.cpp)
    target_link_libraries(desktopfiles-test PRIVATE silentdrive Qt6::Core)
    # Recently used apps: which systemd units are app starts, and the UnitNew signal from a stand-in user manager.
    # What an app says about its button on the taskbar: a number and how far it is.
    add_executable(launcherentries-test test/launcherentries_test.cpp src/launcherentries.cpp)
    target_link_libraries(launcherentries-test PRIVATE Qt6::Core Qt6::DBus)
    add_executable(appstarts-test test/appstarts_test.cpp src/appstarts.cpp)
    target_link_libraries(appstarts-test PRIVATE Qt6::Core Qt6::DBus)
    # The controller overlay's input: Guide by press or hold, directions, A and B, Steam's games, from fake devices.
    add_executable(gamepads-test test/gamepads_test.cpp src/gamepads.cpp)
    target_link_libraries(gamepads-test PRIVATE Qt6::Core)
    # Settings the shell follows from kdeglobals: one click to open, and the length of animations (0 = none).
    add_executable(kdeglobaal-test test/kdeglobaal_test.cpp src/kdeglobaal.cpp src/kdebestand.cpp src/drives.cpp)
    target_link_libraries(kdeglobaal-test PRIVATE Qt6::Core)
endif()
