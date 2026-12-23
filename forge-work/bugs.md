# Bugs

## B001 [medium] [fixed] Website, phone width: Tab after opening the menu skips its links, and Escape does not close it
case: F01-K4   screen: S01-home   build: 9886c70   browser: Chromium, 390px wide
steps: open the website at 390px, Tab to Menu, press Enter, press Tab
expected: the focus goes to the first menu link; Escape closes the menu and gives the focus back to Menu
actual: the next Tab lands on "Download BugOS" in the hero (the links come before the button in the page); Escape does nothing (WCAG 2.4.3)
evidence: e2e/edge.spec.ts "F01-K4", forge-work/test/evidence/F01-K4.png
fixed in: bd97113

## B002 [medium] [fixed] Website: the header language link shows "NL" but is named "Nederlands"
case: F01-A1   screen: S01-home   build: 9886c70   browser: Chromium, 1440px wide
steps: open the website; read the accessible name of the language link in the header
expected: the name contains the visible label "NL" (WCAG 2.5.3 Label in Name: saying "click NL" works)
actual: the name is "Nederlands" only
evidence: e2e/edge.spec.ts "F01-A1 /", forge-work/test/evidence/F01-A1-home.png
fixed in: bd97113

## B003 [low] [fixed] Website: the footer language link is a 71x22 px tap target
case: walk   screen: S01-home, S02-nl   build: 9886c70   browser: Chromium, all widths, light and dark
steps: walk / and /nl.html; walkcheck.py
expected: tap targets at least 24 px high (WCAG 2.5.8)
actual: 22 px high
evidence: forge-work/test/walk.json round r1 (rule tap target)
fixed in: bd97113

## B004 [high] [fixed] Settings promise a clipboard history (Win + V) that the BugOS desktop does not have
case: P-01   screen: Settings > Privacy, Settings > Keyboard   build: 9886c70   browser: BugOS shell session (BUGOS_SCHIL=1)
steps: open Settings > Privacy; switch "Keep after restarting" or press "Clear clipboard history"; press Win + V
expected: a clipboard history that Win + V opens, and Clear empties it
actual: Klipper only runs in plasmashell's tray, which the BugOS shell replaces: nothing reads klipperrc, Win + V is not bound, and Clear fails over D-Bus ("did not fully work")
evidence: tools/test_settings_meer.py "clipboard history: not in the BugOS shell"
fixed in: 48cd9f2 (the Clipboard card and the Win + V row are hidden in the BugOS shell; the journal says why. A real clipboard history in the shell is a feature for later.)

## B005 [medium] [fixed] The shortcut list shows Win + X, which nothing binds
case: P-02   screen: Settings > Keyboard   build: 9886c70   browser: BugOS shell session
steps: open Settings > Keyboard; press Win + X
expected: the quick list (the start button's menu) opens
actual: nothing; bugos-shell registers only Meta and Alt+F1 with kglobalaccel (shell/src/schil.cpp:75-108). Win + A and Win + N are not bound either (docs/PROGRAMMAS.md)
evidence: shell/src/schil.cpp:83-85, system_files/usr/lib/bugos/python/bugos_config_meer.py SNELTOETSEN
fixed in: 21fa304 (Win+X is registered with kglobalaccel and opens the Start button's menu on the main screen; tested in test_shell.py and test_shell_dbus.sh)

## B006 [medium] [fixed] "Animation effects" off does not stop the shell's own animations
case: P-03   screen: Settings > Accessibility > Visual effects; Light mode   build: 9886c70   browser: BugOS shell session
steps: switch Animation effects off; open Start, the quick menu, a notification
expected: no fades or slides
actual: KWin follows AnimationDurationFactor=0, the shell does not: LaagVenster.qml (160 ms), Shell.qml (notifications 200 ms), Paneel.qml (220 ms), Takenlijst.qml (150 ms) keep animating
evidence: system_files/usr/share/bugos/shell/LaagVenster.qml:44-45, Shell.qml:1381-1382
fixed in: f9473b6 (every shell and plasmoid animation duration is multiplied by AnimationDurationFactor from kdeglobals, read live)

## B007 [medium] [fixed] "Double-click to open" off is ignored on the desktop
case: P-04   screen: Settings > Accessibility (mouse)   build: 9886c70   browser: BugOS shell session
steps: switch Double-click to open off; click a file on the desktop once
expected: it opens, as in Files
actual: one click only selects; the desktop always needs a double click
evidence: system_files/usr/share/bugos/shell/Bureaublad.qml:603-628
fixed in: 8055c48 (the desktop reads SingleClick from kdeglobals, live)

## B008 [medium] [fixed] The taskbar and lock screen clock ignore 12-hour time
case: P-05   screen: Settings > Time and language > Formats   build: 9886c70   browser: BugOS shell session
steps: pick a format with 12-hour time (for example English, United States)
expected: "2:05 PM like the clock on the taskbar", as the setting says
actual: the taskbar (Paneel.qml:722) and the lock screen (LockScreen.qml:290) always show HH:mm
evidence: system_files/usr/lib/bugos/python/bugos_settings_account.py:46-47
fixed in: ae588c1 (both clocks use the locale's short time format)

## B009 [medium] [fixed] Display > Theme shows a greyed-out "Automatic, coming later" tile
case: P-06   screen: Settings > Display   build: 9886c70   browser: offscreen
steps: open Settings > Display
expected: only choices that work (product rule: no greyed-out rows, no "coming later")
actual: a third tile that cannot be picked
evidence: tools/test_native_layout.py "D05"
fixed in: 04ab588

## B010 [low] [fixed] The Dock taskbar caption says "clock in the corner" also when the clock is next to the apps
case: P-07   screen: Settings > Taskbar   build: 9886c70   browser: offscreen
steps: pick Dock, then Clock and quick menu: With your apps
expected: the caption does not contradict the choice
actual: "only as wide as your apps, clock in the corner"
evidence: tools/test_quickmenu.py "the Dock caption does not say where the clock is"
fixed in: 46124e6

## B011 [low] [fixed] Developer mode leaves VS Code's terminal in the sandbox until the next sign-in
case: P-08   screen: Settings > For developers   build: 9886c70   browser: offscreen (fakes)
steps: turn developer mode on; open VS Code's terminal
expected: a host shell with git, node, gcc (as after installing VS Code from the Store)
actual: bugos-developer installs VS Code without the host-terminal step; it only happens at the next sign-in
evidence: tools/test_os_system.sh "developer mode: VS Code's terminal gets the host shell right away"
fixed in: 5e2c093

## B012 [low] [fixed] Drivers: the Dutch text names the Display page "Beeldscherm"; it is called "Scherm"
case: P-09   screen: Store > Drivers   build: 9886c70   browser: offscreen
steps: a screen that is turned off in Settings; read its line in Drivers (Dutch)
expected: "Instellingen > Scherm"
actual: "Instellingen > Beeldscherm"
evidence: system_files/usr/lib/bugos/python/bugos_store_drivers.py:64
fixed in: 1c33c7f

## B013 [medium] [fixed] Task Manager's App history keeps every process that ever ran
case: L-01   screen: Task Manager > App history, open for hours   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: 2 entries; the totals stay the same
actual: ended processes are kept one by one; 2000 short helpers took the history from 51 to 2051 entries
evidence: tools/test_task_manager.py (3000 helpers)
fixed in: ffead07

## B014 [low] [fixed] The Downloads watcher remembers every notified file in memory
case: L-01   screen: the session's download watcher   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: at most 300
actual: the in-memory list grows with every file; only the state file was capped
evidence: tools/test_download_apps.py
fixed in: 6b67bbb

## B015 [medium] [fixed] Phone Link keeps every finished transfer until Share is opened
case: L-01   screen: Phone Link session agent, a day of transfers   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: finished jobs forgotten after a minute
actual: 8640 finished jobs kept
evidence: tools/test_phone_link.py
fixed in: ca8683d

## B016 [medium] [fixed] Every list row keeps a new line-icon painter forever
case: L-01   screen: Settings, all pages opened in turn   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: one shared icon per name and colour
actual: 1476 more painters per round (about 132 KB)
evidence: tools/test_settings.py (1000 calls)
fixed in: d37d0ba

## B017 [low] [fixed] Question dialogs stay in memory after they are answered
case: L-01   screen: any app's yes/no or text question   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: deleted once answered
actual: the dialog stays a hidden child of its window
evidence: tools/test_settings.py
fixed in: 5b0629e

## B018 [low] [fixed] The Store keeps every screenshot it ever loaded
case: L-01   screen: Store, many app pages opened   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: the last 32
actual: 201 pictures kept after 200 apps
evidence: tools/test_native_store.py
fixed in: 909cee7

## B019 [medium] [fixed] Settings keeps every dialog it ever opened
case: L-01   screen: Settings, a dialog opened 100 times   build: 9886c70   browser: Python 3.12, PySide6 6.12, offscreen
steps: drive the code in a loop and count the objects it keeps (tracemalloc, gc, QApplication.allWidgets)
expected: deleted once closed (43 dialogs in 17 pages)
actual: about 20 widgets kept per opening (673 to 2723)
evidence: tools/test_settings.py
fixed in: bfda36e

## B020 [medium] [fixed] The taskbar remembers every window it ever saw
case: L-09   screen: taskbar, a long session   build: 9886c70   browser: bugos-shell, Qt 6.12 offscreen, test model
steps: open and close 300 windows
expected: only the open windows are remembered
actual: seenWindows kept 313 ids with 13 windows open, and grew for as long as the shell ran
evidence: tools/test_taskbar.py
fixed in: 6d7e06e

## B021 [medium] [fixed] The tray keeps every old picture an app sends for its icon
case: L-10   screen: system tray, an app that draws its own icon   build: 9886c70   browser: bugos-shell, Qt 6.12 offscreen
steps: let a tray app send new icon pixels many times, then stop it
expected: only the current picture is kept, and it is freed when the app goes
actual: every picture stayed until a 400-entry cap (about 6.4 MB with 64 px icons)
evidence: shell/test/systeemvak_test.cpp
fixed in: 7bc47cc

## B022 [low] [fixed] The desktop's crash message is always in Dutch
case: V-01   screen: classic desktop, after bugos-shell crashed three times   build: 0a48864   browser: BugOS 2026.12.21 (bash 5.3)
steps: let bugos-shell crash three times in a row on an English desktop
expected: a notification in your language
actual: "Het nieuwe BugOS-bureaublad startte niet goed" in Dutch, whatever the language is
evidence: tools/test_os_system.sh
fixed in: 0a5c18a

## B023 [critical] [fixed] Nobody can sign in to Google Drive in Cloud backup
case: V-02   screen: Cloud backup, Google Drive   build: 0a48864   browser: BugOS 2026.12.21 (rclone 1.76)
steps: open Cloud backup, choose Google Drive
expected: the browser opens to sign in
actual: "a question BugOS does not know": rclone 1.76 asks one more question, and BugOS gave its default (no)
evidence: tools/test_cloud_backup.py (also with the real rclone in the image)
fixed in: 5ada212

## B024 [low] [fixed] The boot screen pictures come out different on a computer with its own Inter font
case: V-03   screen: boot screen (built from the repository)   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: run tools/plymouth/make.py on a computer that has another font called Inter
expected: the same pictures everywhere
actual: other sizes, and tools/test_plymouth.py fails
evidence: tools/test_plymouth.py
fixed in: a978e20

## B025 [high] [fixed] The radio does not start again after a pause
case: V-04   screen: Music, Radio   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: play a station, press pause, wait a minute, press play
expected: the live station
actual: old sound, or "cannot be reached now" while the station is on the air; choosing the station again fails in the same way
evidence: tools/test_muziek.py
fixed in: c609524

## B026 [medium] [fixed] BugOS Welcome opens on top of KDE's account wizard
case: V-05   screen: first start of an installation without a user   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: start a new installation that has no user yet
expected: only the wizard that makes your account
actual: Welcome opens too, and sets everything for an account nobody uses
evidence: tools/test_files.py
fixed in: 320dbc0

## B027 [low] [fixed] The sign-in screen shows half a figure instead of your initial
case: V-06   screen: sign-in screen   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: start the computer with an account without a photo
expected: the first letter of your name in the red circle, as on the lock screen
actual: SDDM's own default face, cut off
evidence: tools/test_sddm_thema.py
fixed in: 3d105d6

## B028 [low] [fixed] The sign-in screen has another font than the rest of BugOS
case: V-07   screen: sign-in screen   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: compare the sign-in screen with the lock screen
expected: Inter on both
actual: Noto Sans on the sign-in screen
evidence: tools/test_sddm_thema.py
fixed in: 8a6bf8f

## B029 [low] [fixed] The unlock screen of an encrypted disk puts Dutch first
case: V-08   screen: unlock screen (disk password)   build: 0a48864   browser: Plymouth theme pictures
steps: start a computer with an encrypted disk
expected: English first (BugOS is English first)
actual: Dutch on top and big, and the Caps Lock warning only in Dutch
evidence: tools/test_plymouth.py
fixed in: 917e53f

## B030 [low] [fixed] Welcome sends you to the wrong corner for Start
case: V-09   screen: Welcome, last page   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: finish Welcome
expected: where Start really is: in the middle of the taskbar by default
actual: "Click the ladybug at the bottom left"
evidence: tools/test_edges.py
fixed in: 3594a8b

## B031 [low] [fixed] A "Beta" badge on its own on Gaming and coding
case: V-10   screen: Settings, Gaming and coding   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the page before you played a game
expected: no badge without its heading
actual: the heading "Recent games" is hidden, its badge is not
evidence: tools/test_settings_search.py
fixed in: 3409a89

## B032 [low] [fixed] The line "Applies while Do not disturb is on" sticks to the edge of its card
case: V-11   screen: Settings, Notifications   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Notifications and look at Priority notifications
expected: the line starts where the icons of the rows do, with room around it
actual: it stands in the corner, against the edge
evidence: tools/test_settings_dependencies.py
fixed in: 3409a89

## B033 [low] [fixed] "1 files", "1 characters", "1 new notifications"
case: V-12   screen: Settings, Files, Text Editor, Terminal and the clock (25 texts)   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: look at any of these texts with a count of one
expected: "1 file"
actual: only a plural
evidence: tools/test_edges.py checks every text with a count, in Python and QML
fixed in: 00b0038 d4fee6c

## B034 [low] [fixed] An empty My apps says something that is no longer true
case: V-13   screen: Settings, My apps, no apps installed   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open My apps on a new installation
expected: what this list is for
actual: "BugOS itself adds as little as possible: only something to open photos and PDFs"
evidence: tools/test_app_options.py
fixed in: 00b0038

## B035 [medium] [fixed] Many AppImages lose their icon in the start menu, and some also their name
case: STO01   screen: AppImage install window, start menu   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: install an AppImage whose icon or .desktop file is a link into usr/share (the layout of electron-builder and of the AppImage documentation)
expected: the start menu shows the program's own name and icon
actual: a generic icon, and with the documented layout the name ".nieuw"
evidence: tools/test_programmas.py
fixed in: 0d2bcec

## B036 [high] [fixed] Installing a second AppImage that BugOS cannot read deletes the first one
case: STO02   screen: AppImage install window   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: install two different AppImages without a squashfs that BugOS can read (type 1, or DwarFS)
expected: both programs are installed, each under its own name
actual: both were called ".nieuw", and the second one replaced the first on the disk and in the start menu
evidence: tools/test_programmas.py
fixed in: fc18966

## B037 [high] [fixed] Switch to BugOS for Nvidia says nothing about the driver key that Secure Boot needs
case: STO03   screen: Store, Drivers   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: on a computer with an Nvidia card and Secure Boot on, choose Switch at the graphics card and restart
expected: the Store adds the driver's key, as the installer does, and says what to do on the blue screen
actual: the Store only downloaded the other BugOS: no key and no word about it; when the driver then did not run, the page called an RTX 3070 "an older Nvidia card"
evidence: tools/test_drivers.py
fixed in: 233b8a9 0d68ce4

## B038 [medium] [fixed] An almost full disk is reported as "Are you online?"
case: STO04   screen: Store, Settings > Updates, Welcome, packages, Developer mode   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: install an app or update BugOS while less free space is left than flatpak or ostree wants to keep (min-free-space)
expected: a message that the disk is full
actual: "Are you online?", although gigabytes were free and the internet worked
evidence: tools/test_store_queue.py, tools/test_os_settings.py, tools/test_os_system.sh, tools/test_package.sh
fixed in: dea5043

## B039 [medium] [fixed] Half a package, or one for ARM, is only noticed after a box was made, and without a reason
case: STO05   screen: install window for .rpm and .deb   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a .rpm or .deb that was not fully downloaded, or that is made for an ARM processor
expected: BugOS says at once that the file is damaged or made for a different processor
actual: a box was downloaded and set up first (5 to 15 minutes), then "Installing ... did not work" without a reason, and the box stayed
evidence: tools/test_package.sh
fixed in: d3233fd

## B040 [medium] [fixed] Switch to BugOS for Nvidia is advised for cards that its driver does not support
case: STO06   screen: Store, Drivers   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Drivers on the normal BugOS with an Nvidia card from before about 2018 (GTX 1050 Ti, GT 730)
expected: the page says that this older card works with the open driver, without a Switch button
actual: "Better with BugOS for Nvidia" with a Switch button: a download of a few GB for nothing
evidence: tools/test_drivers.py
fixed in: 24fe45f

## B041 [medium] [fixed] Switching to BugOS for Nvidia and firmware updates: messages erased, Switch offered twice, closing asks nothing
case: STO07   screen: Store, Drivers   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose Switch or update the firmware of a device, look at the message, close the Store meanwhile, and open Drivers again before the restart
expected: the message stays, closing the Store waits and says why, and a version that is ready offers Restart
actual: the messages disappeared at once, the Store closed in the middle of the work, and Switch was offered again
evidence: tools/test_drivers.py, tools/test_devices.py
fixed in: e293f28

## B042 [medium] [fixed] The daily update deletes the files of an app that is running
case: STO08   screen: apps straight from their maker (Claude Desktop, ChatGPT, Perplexity)   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: keep such an app open (tried with a small test app) while the daily update installs a newer version of it
expected: the running app keeps its own files, and is updated when it is not open
actual: its folder was replaced while it ran: new windows got the new version's files, or none
evidence: tools/test_store_direct.py
fixed in: 6b73939

## B043 [medium] [fixed] "Is installed" for an AppImage that cannot work (for ARM, or half a download)
case: STO09   screen: AppImage install window   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: install an AppImage for an ARM processor, or one whose download stopped half-way, and choose Open
expected: BugOS says before installing that the file is made for a different processor or is damaged
actual: "... is installed", the file was moved out of Downloads, and Open closed the window without a word
evidence: tools/test_programmas.py
fixed in: e421fd7

## B044 [medium] [fixed] A full disk during an AppImage install leaves a stuck window and takes the download away
case: STO10   screen: AppImage install window   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: install an AppImage while the disk is full
expected: the message that the computer is full, and the download is still in Downloads
actual: the window stayed on "Installing..." with dead buttons and the download was gone, or half a copy stayed behind and filled the disk
evidence: tools/test_programmas.py
fixed in: e132c22

## B045 [medium] [fixed] "Get it now" does nothing while something is being installed
case: STO11   screen: Store, search, right after BugOS was installed   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: while an app is being installed, search for something and choose Get it now
expected: the list of all apps is fetched as soon as the downloads are done, and the page says so
actual: no message, and the list was not fetched afterwards either
evidence: tools/test_native_store.py
fixed in: e5022c8

## B046 [medium] [fixed] "Removing ... did not work" is erased before anyone can read it
case: STO12   screen: Store, My apps   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: remove an Android app or an app straight from its maker while removing fails
expected: the message stays on the page
actual: the page was drawn again right after the message, which erased it
evidence: tools/test_store_queue.py
fixed in: 448e190

## B047 [medium] [fixed] Drivers calls parts that work "No driver"
case: STO13   screen: Store, Drivers   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Drivers with a USB-C to HDMI adapter, a smart card reader or an Elan fingerprint reader connected
expected: no warning: these parts work without a kernel driver
actual: "No driver is working for this device", with an orange warning at the top of the page
evidence: tools/test_devices.py
fixed in: 21e0d90

## B048 [low] [fixed] A dropped connection: a broken file counts as installed, and one server stops all other updates
case: STO14   screen: Store and the daily update, apps straight from their maker   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: let the connection drop halfway through the download of an app, or let one server hang up during the daily update
expected: the app is not installed, and the other apps are still updated
actual: half a file was installed and stayed "up to date", and the update of all other apps stopped with a traceback
evidence: tools/test_store_direct.py
fixed in: 21d0bb7

## B049 [low] [fixed] An app that is installed twice cannot be removed, and the Store loses all sizes
case: STO15   screen: Store, My apps and app pages   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: install a Flatpak app both for everyone and for one user (Flathub in both places), then remove it in the Store
expected: the app is removed, and the Store shows the sizes of apps
actual: removing always failed with "Please try again", and no sizes were shown
evidence: tools/test_store_queue.py, tools/test_native_store.py
fixed in: 2806de2

## B050 [low] [fixed] The firmware service does not answer, and BugOS says that there is nothing to update
case: STO16   screen: Store, Drivers   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Drivers while the firmware service (fwupd) does not run
expected: the message that the firmware service does not answer
actual: "No device in this computer gets firmware updates"
evidence: tools/test_devices.py
fixed in: 61f0475

## B051 [low] [fixed] A removal or repair that failed has no "Try again"
case: STO17   screen: Store, Downloads   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: let removing or repairing a Flatpak app fail and open Downloads
expected: the row has a Try again button
actual: the row said "Please try again" without a button to do it
evidence: tools/test_store_queue.py
fixed in: eabdeb1

## B052 [low] [fixed] "Go back" with a pinned version says "Done", and another version starts
case: STO18   screen: Settings > Updates, Go back   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: pin a version (ostree admin pin), install an update and choose Go back
expected: the version from before the update starts next
actual: "Done", but the next start was another version, sometimes the update itself; and an error when the older version was chosen at the start while an update was waiting
evidence: tools/test_os_system.sh
fixed in: 2627ff8

## B053 [low] [fixed] Web apps lose the line that links their window to their icon
case: STO19   screen: taskbar, Microsoft 365 and other web apps   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a web app, then sign in again or open the Store
expected: the starter keeps the window class that bugos-webapp wrote
actual: the starter was written again without it, until the app was opened the next time
evidence: tools/test_store_m365.py
fixed in: 3b81931

## B054 [low] [fixed] The log of .jar programs only grows
case: STO20   screen: Java programs (.jar)   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: start a .jar program that prints a lot several times
expected: the log starts again with every run, and one old log is kept
actual: everything was added to the same file, which was never made smaller
evidence: tools/test_jar.sh
fixed in: ee306cf

## B055 [medium] [fixed] The page of an app opens with the mouse only
case: STO21   screen: Store, all app cards   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: go through the cards of the Store with Tab, and press Enter on a card
expected: the card takes the focus, opens the app's page and has a name for a screen reader
actual: Tab only stopped at the buttons in the card, and nothing opened the page
evidence: tools/test_native_store.py
fixed in: 124130a

## B056 [low] [fixed] Microsoft 365 on a full disk: Install says nothing and leaves an empty starter
case: STO22   screen: Store, Microsoft 365   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose Install or Install all while the disk is full
expected: the message that it did not work, and no starter
actual: no message, and an empty starter that made the app look installed
evidence: tools/test_store_m365.py, tools/test_programmas.py
fixed in: 4762507

## B057 [low] [fixed] Explaining paragraphs on most pages of the Store
case: STO23   screen: Store, 17 of 19 pages   build: 3594a8b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the pages of the Store in a window of 1200 pixels
expected: one line of description per page
actual: ten texts of more than one line, one of them on 15 pages
evidence: tools/test_store_catalogus.py
fixed in: 21f84fa

## B058 [medium] [fixed] The PDF reader shows the wrong zoom
case: V-14   screen: PDF, "fit width"   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a PDF; make the window larger
expected: the percentage you really see
actual: "50%" while the page is at 108%
evidence: tools/test_pdf.py
fixed in: bfdf7e2

## B059 [medium] [fixed] Print in Photos opens a bare window of Qt
case: V-15   screen: Photos, Print   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a photo, press Ctrl+P
expected: the BugOS Print window, as in PDF and the Text editor
actual: Qt's own window, without Save as PDF, and no message about how it went
evidence: tools/test_fotos.py, tools/test_print.py (every own app that prints)
fixed in: 5c29b18

## B060 [medium] [fixed] The website names buttons that do not exist, and calls Steam built in
case: V-16   screen: website, S01-home, both languages   build: 0a48864   browser: Chromium, 1440px wide
steps: compare every quoted name on the page with BugOS
expected: the names that are really there; Steam comes from the Store
actual: "Make a backup", "Choose a USB stick", "Back to previous version" do not exist, and "Steam is built in"
evidence: tools/test_edges.py (every quoted name on the page)
fixed in: 676106d

## B061 [high] [fixed] After an emoji you cannot type any further on that line
case: V-17   screen: Text Editor; also the name in Rename and Save as   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen, random use)
steps: type an emoji in the Text Editor, then a letter
expected: the letter appears
actual: every next key ends in an error and nothing is typed; Enter in such a line can take a letter away
evidence: tools/test_teksteditor.py, tools/test_kiezer.py
fixed in: 501fe12

## B062 [high] [fixed] Opening a second Windows program during the first preparation stopped both
case: WIN-01   screen: Windows programs, the very first start   build: 676106d   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: open a Windows program on a new computer, open a second one (or the same one again) 2 to 4 seconds later, while BugOS still prepares its Windows folder
expected: the second start waits for the first one, and both programs start
actual: the second start moved the half-made Windows folder away; both programs stopped with "Preparing for Windows programs did not work"
evidence: tools/test_exe.sh
fixed in: daf2dc7

## B063 [high] [fixed] Installed Windows programs were missing from the list, and could be deleted with the last one
case: WIN-02   screen: Your Windows programs, Remove   build: 676106d   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: install a program whose name in the registry has a bracket, an apostrophe or an & (Mozilla Firefox 140.0 (x64 nl), Baldur's Gate), then remove the last other program with "Also remove the Windows folder" on
expected: every installed program is in the list, and the Windows folder stays while a program is left
actual: those programs were not listed, BugOS took another program for the last one and removed the Windows folder with them still in it
evidence: tools/test_programmas.py, tools/test_wine_install.py
fixed in: 2fe19c7

## B064 [medium] [fixed] A .bat or .cmd file in a folder such as "Tool (1)" or "R&D" did not start
case: WIN-03   screen: Files, open a Windows script   build: 676106d   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: put a .bat file in a folder with brackets or an & in its name, open it and choose Yes
expected: the script runs
actual: Windows read the name only up to the & or bracket and nothing ran
evidence: tools/test_exe.sh
fixed in: 3c9d002

## B065 [medium] [fixed] A file that can never run got advice that does not help, and an offer to download 1 GB
case: WIN-04   screen: Files, open an .exe file   build: 676106d   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: open an .exe that is made for ARM, is 16-bit, is a web page or an empty file, or is only half downloaded
expected: one short line that says what is wrong with the file
actual: BugOS offered to try it as a game (about 1 GB to download) and then suggested to add Visual C++
evidence: tools/test_exe.sh, tools/test_wine_install.py
fixed in: 5aaeac5

## B066 [medium] [fixed] "Your Windows programs" hung for up to a minute and then showed no programs
case: WIN-05   screen: Your Windows programs   build: 676106d   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: open "Your Windows programs", once right after signing in and once while a Windows program is running
expected: the window is there at once and shows the programs
actual: the window waited until all of Wine had stopped (8 seconds, or 60 while a program was running) and then said that there were no programs
evidence: tools/test_programmas.py
fixed in: d651b9f

## B067 [medium] [fixed] Extra folders with an unusual name stayed on the stick without a word
case: WIN-06   screen: Get everything from your old PC   build: 676106d   browser: Python 3.12, PySide6 6.12, offscreen
steps: copy a stick with extra folders whose names have a no-break space or a family emoji, or start with a dot
expected: the folders are copied, or the window says which ones are not
actual: they stayed on the stick, and the window said that everything was on BugOS
evidence: tools/test_switch_slimmer.py
fixed in: 308dc2b

## B068 [medium] [fixed] Files of an extra folder with a name that was already there were left behind
case: WIN-07   screen: Get everything from your old PC   build: 676106d   browser: Python 3.12, PySide6 6.12, offscreen
steps: copy a stick with an extra folder "Documents" (from D:) that has another cv.txt than the Documents folder of the account
expected: both files are there, the second one with a second name
actual: the cv.txt from D: stayed on the stick, and nothing said so
evidence: tools/test_switch_slimmer.py
fixed in: 36b4ed3 c0904e2

## B069 [medium] [fixed] A copy that stopped halfway on Windows was shown as complete
case: WIN-08   screen: Get everything from your old PC   build: 676106d   browser: Python 3.12, PySide6 6.12, offscreen
steps: pull the stick out while Windows is still copying (there is no bugos-switch.json yet) and open it on BugOS
expected: the window says that the copy on the stick is not complete
actual: the window said "Everything is on BugOS"
evidence: tools/test_switch_stick.py
fixed in: b634520

## B070 [medium] [fixed] What Windows could not copy was only told when the folders were copied too
case: WIN-09   screen: Get everything from your old PC, summary   build: 676106d   browser: Python 3.12, PySide6 6.12, offscreen
steps: use a stick on which Windows wrote down that some files did not come along, and switch on only the extra folders
expected: the summary names those files and the list on the stick
actual: the summary did not say anything about them
evidence: tools/test_switch_slimmer.py
fixed in: b0727b2

## B071 [medium] [fixed] The list of things to do yourself disappeared when the stick was taken out
case: WIN-10   screen: Get everything from your old PC, summary   build: 676106d   browser: Python 3.12, PySide6 6.12, offscreen
steps: copy everything, take the stick out while the summary is open, then open the window again
expected: the summary stays, and the list can be opened again later
actual: the summary was gone at once, and there was no way to see it again
evidence: tools/test_switch_slimmer.py
fixed in: 895ae47 576f22c

## B072 [low] [fixed] A broken information file on the stick stopped the window from opening
case: WIN-11   screen: Get everything from your old PC   build: 676106d   browser: Python 3.12, PySide6 6.12, offscreen
steps: open the window with a stick whose bugos-switch.json is nested thousands of levels deep
expected: it counts as no information, and the folders can be copied
actual: the window did not open at all
evidence: tools/test_switch_stick.py
fixed in: 193e46a

## B073 [critical] [fixed] Disks erased another drive than the one it showed
case: FIL-01   screen: Disks, Erase the whole drive, Format   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: open Disks with USB stick A in, pull A out and plug in stick B (it gets the same name, /dev/sdb), choose "Erase the whole drive" or "Format" on the card of A and confirm
expected: nothing is erased, and Disks says that the drive has changed or is no longer there
actual: the question was about A, and B was erased; Rename, Repair, Make it mine, Close and Safely remove also acted on B
evidence: tools/test_disks.py
fixed in: 92fc33f

## B074 [critical] [fixed] Deleting the "Not formatted, 1.0 kB" partition took other partitions with it
case: FIL-02   screen: Disks, Delete partition, Format   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Disks with a drive that has the old partition table (MBR) and an extended partition with partitions inside, choose "Delete partition" or "Format" on the "Not formatted, 1.0 kB" partition and confirm
expected: an extended partition is called that, and it cannot be deleted or formatted while there are partitions inside
actual: every partition inside it was gone too, and the question did not name them
evidence: tools/test_disks.py
fixed in: 7d5abe3

## B075 [critical] [fixed] "Merge ... Nothing is deleted" with "Do the same for the next 2" deleted two files
case: FIL-03   screen: Files, copy or move with names that are already there   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: copy a folder and two files to a USB stick that has all three already, tick "Do the same for the next 2" at the question about the folder and choose Merge
expected: the answer holds for the other folders, and there is a new question for the files
actual: Merge was used for the files too and replaced them; on the stick the old ones were deleted for good
evidence: tools/test_files.py
fixed in: b0f795b

## B076 [critical] [fixed] Moving to another drive deleted what was saved in the folder in the meantime
case: FIL-04   screen: Files, cut and paste to a USB stick   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: cut a folder and paste it on a USB stick; while it says "Writing to the stick…", save a file in the old folder (a download that ends, a document you save again), or move a recording that is still running
expected: what is new or changed stays in the old place, and Files names it
actual: the whole old folder was deleted; the new file and the last version were gone everywhere, without a message
evidence: tools/test_files.py
fixed in: 1041ae8 ce34e59

## B077 [critical] [fixed] A link in an archive replaced a whole folder of yours
case: FIL-05   screen: Archives, Extract selected   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: open an archive with a link 'current' in it, select it, Extract selected into a folder that has a folder 'current' with your files, press Replace
expected: your folder 'current' stays, and Archives says that the link was skipped
actual: the folder with everything in it was deleted, not to the trash, and the link took its place; the question said '1 file(s) with the same name'
evidence: tools/test_uitpakken.py
fixed in: 96b96bf

## B078 [critical] [fixed] Installing a downloaded program deleted your saved games, or another program
case: FIL-06   screen: Install app (a program from a downloaded archive)   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: install df_52_01_linux.tar.gz, let the game save in its own folder, install df_52_05_linux.tar.gz; then install two different programs that are both called linux-x64.tar.gz
expected: the saved games are still there, and both programs are in Start
actual: the old folder was deleted with the saved games in it, and the second program replaced the first; nothing was asked or said
evidence: tools/test_download_apps.py
fixed in: b692ea8

## B079 [high] [fixed] Files with é, è or ë in an old Windows zip overwrote each other
case: FIL-07   screen: Archives, Extract all   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: open a zip made by an older Windows with 'José.txt', 'Josè.txt', 'Zoë.txt' and 'Zoï.txt' in it, press Extract all
expected: four files with the right names
actual: every letter that is not UTF-8 became the same mark, so two of the four files replaced the other two, while the window said that 4 files were extracted
evidence: tools/test_uitpakken.py
fixed in: d07cbba

## B080 [high] [fixed] Work saved in a document that was opened from an archive was deleted a day later
case: FIL-08   screen: Archives, double-click on a file in an archive   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: double-click essay.odt in a zip, change it, save it, start Archives again after a day
expected: the program asks where to save the document, or the changed copy is still there
actual: the document was an ordinary file in the cache folder, so saving worked without a word, and the next start after a day deleted it
evidence: tools/test_uitpakken.py
fixed in: a14d64b

## B081 [high] [fixed] The right password of a 7z file was refused every time
case: FIL-09   screen: Archives, a 7z file with a password   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a 7z that was made with a password, press Extract all, type the right password
expected: the files are extracted, or Archives says that it cannot open this kind of file
actual: 'That password is not right. Try again.', every time again; the same for a 7z whose file names are protected too
evidence: tools/test_uitpakken.py
fixed in: 5b0809a

## B082 [medium] [fixed] A RAR with a password was extracted as garbage, with any password
case: FIL-10   screen: Archives, a RAR file with a password   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a RAR 4 file that was made with a password and without compression, press Extract all, type any password
expected: the file is not extracted, and Archives says that it cannot open this kind of archive with a password
actual: Archives wrote the still encrypted bytes as the film or the document, and said 'Done'
evidence: tools/test_uitpakken.py
fixed in: 55e6c80

## B083 [high] [fixed] Quarantine with internet off could still send data out through name lookups
case: FIL-11   screen: Quarantine, Internet off   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: start a program in quarantine with internet off that looks up a name like stolen-text.evil.example
expected: nothing leaves the computer
actual: the computer's own name server took the question and sent it on to the internet
evidence: tools/test_quarantaine.py
fixed in: 256a342

## B084 [high] [fixed] Quarantine could not start a downloaded AppImage or an app from the home folder
case: FIL-12   screen: Quarantine   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: download an AppImage, right-click it, Open in quarantine, Start; the same with a program file in Downloads
expected: the app starts in quarantine
actual: it stopped at once with 'Permission denied' or 'No such file or directory' in its output
evidence: tools/test_quarantaine.py
fixed in: 3247e96

## B085 [high] [fixed] An external drive of more than 2 TB kept only 2.2 TB after Erase or Set up
case: FIL-13   screen: Disks, Erase drive; Files, Set up; Backup, set up or empty a drive   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: erase an external drive of 4 TB in Disks, or set up a new one in Files, with exFAT
expected: one partition over the whole drive
actual: the drive got the old partition table (MBR), with one partition of 2.2 TB; the other half was gone, and the message said it was ready to use
evidence: tools/test_disks.py, tools/test_files.py, tools/test_backup.py
fixed in: 960ae5f

## B086 [high] [fixed] One unreadable file, socket or pipe in a folder, and nothing was copied
case: FIL-14   screen: Files, copy a folder   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: copy a folder with five photos and one socket, one pipe or one file you may not read
expected: the photos are copied, and Files names the one that could not go along, with the reason
actual: the whole copy was thrown away, with a message that blamed the drive or said "something went wrong", without the name of the file
evidence: tools/test_files.py
fixed in: a6dc74e

## B087 [medium] [fixed] A folder copied from a CD, DVD or ISO file could never be deleted
case: FIL-15   screen: Files, copy a folder from a CD   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: copy a folder from a CD, DVD or ISO file to Documents; choose Delete on the copy, or put it in another folder, delete that one and empty the trash
expected: the copy goes to the trash, and the trash becomes empty
actual: "Permission denied"; with such a folder in it the trash could never be emptied, and nothing could be put in the copy
evidence: tools/test_files.py
fixed in: 5881ec9

## B088 [medium] [fixed] A starter from an archive ran its command at once and could look like a PDF
case: FIL-16   screen: Archives, Extract all to the desktop   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: extract a .tar.gz with a .desktop file that calls itself Invoice.pdf to the desktop, double-click it
expected: a question before a program from the internet starts
actual: its command ran at once, under the name and icon of a PDF
evidence: tools/test_uitpakken.py
fixed in: f70fc60

## B089 [medium] [fixed] Dropping files on the desktop could fail without a word
case: FIL-17   screen: Desktop   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: with a full drive, drag a film from a USB stick to the desktop
expected: a message that the film could not be copied because the drive is full
actual: nothing appears and nothing is said; the reason only goes to the log
evidence: tools/test_shell.py, tools/test_start_data.py
fixed in: 600d6ba

## B090 [medium] [fixed] The icons on the desktop could not be used with the keyboard
case: FIL-18   screen: Desktop, icons   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Click an empty part of the desktop, press the arrow keys, Home or a letter; press Ctrl+A and then Enter, Delete, F2 or the menu key
expected: The keys choose an icon with a visible focus ring, Enter opens, Delete puts in the trash, F2 renames, the menu key opens the menu
actual: Only Esc and Ctrl+A did something; no key chose, opened, deleted or renamed an icon, and the desktop had no Rename at all
evidence: tools/test_shell.py, tools/test_files.py
fixed in: ce41237

## B091 [high] [fixed] Two files with the same name from two folders: Replace lost the first one
case: FIL-19   screen: Files, move with Replace and "Do the same for the next"   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: pick 2025/tax.pdf and 2026/tax.pdf in search results, move them to a USB stick that has an old tax.pdf, choose Replace and tick "Do the same for the next 1"
expected: the old file is replaced, and both new files are on the stick
actual: the second file replaced the first one, which was gone for good; the message said "2 items moved"
evidence: tools/test_files.py
fixed in: b31753b

## B092 [medium] [fixed] Ctrl+Z after Rename undid an older delete
case: FIL-20   screen: Files, Rename and Undo   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: delete a file; rename another file; press Ctrl+Z
expected: the renamed file has its old name again
actual: the deleted file came back and the new name stayed; after copying a file and renaming the copy, Ctrl+Z said "the drive stopped responding (was it unplugged?)"
evidence: tools/test_files.py
fixed in: c8aaa24

## B093 [medium] [fixed] "Erase everything" in Files erased the twin of the stick you chose
case: FIL-21   screen: Files, right-click a USB stick, Erase   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: have two sticks of the same brand and size without a name; choose Erase everything on the first one; while the question is open, take it out and plug in the second one; choose Erase everything
expected: nothing is erased, and Files says that the stick is no longer there
actual: the second stick was erased; Rename, Repair, Make it mine and Safely remove did not check the drive at all
evidence: tools/test_files.py, tools/test_backup.py
fixed in: 037c9d4

## B094 [medium] [fixed] Files stood still while a drive was slow, and left the folder of a stick that was still there
case: FIL-22   screen: Files, a folder on a USB stick; Open and Save windows   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: open a folder on a stick while lsblk needs 2 seconds, then 6 seconds
expected: the window keeps working and stays in the folder
actual: every 3 seconds the window stood still for as long as lsblk took; above 4 seconds it went to Home with "'STICK' was removed"
evidence: tools/test_files.py, tools/test_kiezer.py
fixed in: 67266e2

## B095 [medium] [fixed] Disks said "still busy" about an SD card that could go out, and Files said a drive could go out while a hidden part was open
case: FIL-23   screen: Disks and Files, Safely remove   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: put an SD card in a built-in reader; choose Safely remove in Disks; the same in Files with the start-up part of the card open
expected: "You can now safely remove it" once nothing on the card is open, and only then
actual: Disks said "still busy. Close what is open on it and try again" about a closed card; Files said it could go out while its start-up part was still open
evidence: tools/test_disks.py
fixed in: 9533155

## B096 [medium] [fixed] An external drive that BugOS opens at start-up could be erased without a warning
case: FIL-24   screen: Disks, Erase the whole drive; Files, Erase (delete everything)   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: put an external drive in /etc/fstab; choose Erase the whole drive in Disks, or Erase in Files
expected: refused, with the same reason as for Delete partition
actual: the whole drive was erased; without "nofail" the computer then starts in emergency mode
evidence: tools/test_disks.py
fixed in: e7217ac

## B097 [medium] [fixed] A USB drive with an old Linux on it had no "Safely remove", and an erase that always refused
case: FIL-25   screen: Files, menu of an external drive with an old system   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: plug in a USB drive with an old Linux on it; right-click it in Files
expected: "Safely remove", and only actions that work
actual: no "Safely remove"; "Erase and use as extra storage…" always answered "You cannot erase this drive here."
evidence: tools/test_files.py
fixed in: 7f3bec6

## B098 [medium] [fixed] An NVMe drive that is nearly worn out was "Healthy" in Disks
case: FIL-26   screen: Disks, health of an NVMe drive   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Disks on a computer with an NVMe drive that has used 97 % of its life
expected: "Warning · 97% worn"
actual: "Healthy", without the percentage; Disks asked udisks for a property that does not exist
evidence: tools/test_disks.py
fixed in: 11207ca

## B099 [medium] [fixed] Files with a name of 243 to 255 bytes could not be copied or moved to another drive
case: FIL-27   screen: Files, copy and paste   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: copy a file whose name is 245 letters long, or 82 Chinese characters, to another folder
expected: the file is copied
actual: "File name too long", or "the name has a character this drive does not allow"; the name itself is fine
evidence: tools/test_files.py
fixed in: 1345fb8

## B100 [medium] [fixed] Files said that a folder with %20 in its name does not exist
case: FIL-28   screen: Files, address bar; "bugos-files <folder>"   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: make a folder "My%20Holiday%20Photos", open it, press Ctrl+L and Enter; or run bugos-files with that folder
expected: the folder opens
actual: "does not exist", and from another app Files opens Home; %20Holiday% was taken for a Windows variable
evidence: tools/test_files_windows.py
fixed in: a104567

## B101 [medium] [fixed] The file chooser could not open some files and gave an app a folder to save in
case: FIL-29   screen: Open and Save windows in every app   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: click a file called " letter.odt" and press Open; or save "Report" as PNG in a place that has a folder "Report.png"
expected: the file you clicked on opens; for the folder BugOS asks for another name
actual: "That file does not exist"; for the folder it asked to replace the old file and gave the app the folder
evidence: tools/test_kiezer.py
fixed in: a6fd178

## B102 [medium] [fixed] A folder chosen from a tar backup gave '0 files extracted'
case: FIL-30   screen: Archives, Extract selected   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: open a backup that was made with 'tar czf backup.tar.gz .', select the folder photos, press Extract selected
expected: the folder with its files is extracted
actual: the bottom of the window said '0 files selected' and nothing was extracted, because the archive calls the folder './photos'
evidence: tools/test_uitpakken.py
fixed in: 33f0c04

## B103 [medium] [fixed] An ordinary backup got a security warning
case: FIL-31   screen: Archives, opening an archive   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: open a backup that was made with 'tar czf backup.tar.gz .', and a zip from a Mac with '1:2 cup pancakes.pdf' in it
expected: no warning, and all files are extracted
actual: '1 file(s) in this archive point outside the folder' for the folder itself, and the file with '1:' in its name was left out as not safe
evidence: tools/test_uitpakken.py
fixed in: acdbe8d

## B104 [medium] [fixed] Compress failed on a file from before 1980, and said that the zip was damaged
case: FIL-32   screen: Archives, Compress to zip   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: compress a folder with a file that is dated 1 January 1970 (every file copied from /usr on BugOS)
expected: a zip with all the files
actual: no zip was made, and Archives said 'wallpapers.zip is damaged or not fully downloaded. Download it again.'
evidence: tools/test_uitpakken.py
fixed in: b08f11f

## B105 [medium] [fixed] Compress left out a folder it may not read, and said 'Done'
case: FIL-33   screen: Archives, Compress to zip   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: as an ordinary user, compress a folder that has a subfolder without permission to read it
expected: Archives names the folder that is not in the zip
actual: the subfolder was in the zip as an empty folder, and the window only said 'Done'
evidence: tools/test_uitpakken.py
fixed in: d3fccbd

## B106 [medium] [fixed] Extracting several archives stopped at the first damaged one
case: FIL-34   screen: Archives, Extract all from Files   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: select three archives in Files of which the first is damaged, right-click, Extract all
expected: the two good ones are extracted, and the window names the damaged one
actual: nothing was extracted, and the window only spoke about the first one
evidence: tools/test_uitpakken.py
fixed in: 7ecc1da

## B107 [medium] [fixed] Extract all from Files left files out without a word
case: FIL-35   screen: Archives, Extract all from Files   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: right-click an archive in Files that has files with an unsafe place, Extract all
expected: the window says how many files were left out and why
actual: the window closed as if everything had been extracted
evidence: tools/test_uitpakken.py
fixed in: 4b8aefe

## B108 [medium] [fixed] An archive with a link could not be extracted to a USB stick
case: FIL-36   screen: Archives, Extract all to   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: extract an archive with a program for Linux (it holds a link) to a USB stick with FAT or exFAT
expected: the files are on the stick, and Archives names the link that the stick cannot store
actual: nothing was on the stick, and Archives said 'damaged or not fully downloaded. Download it again.'
evidence: tools/test_uitpakken.py
fixed in: 674ab94

## B109 [low] [fixed] A file too big for a stick was reported as 'Nothing can be put in that folder'
case: FIL-37   screen: Archives, Extract all and Compress to zip   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: extract an archive with a file of more than 4 GB on a stick with FAT
expected: the rest is extracted, and the window says which file is larger than 4 GB
actual: nothing was extracted, with the advice to choose another folder
evidence: tools/test_uitpakken.py
fixed in: 4694479

## B110 [medium] [fixed] Opening a file from a .gz had no size limit, and froze the window
case: FIL-38   screen: Archives, open or drag a file out of an archive   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: open a .gz that holds a very big file and double-click that file
expected: above 512 MB the window says that the file is too big, and it keeps working meanwhile
actual: the whole file was put in the hidden cache folder, however big it was; the window did not answer and had no Stop
evidence: tools/test_uitpakken.py
fixed in: 59c3238

## B111 [medium] [fixed] Install of a downloaded program froze the window first
case: FIL-39   screen: Install app window   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: download a big program as .tar.gz, open it, press Install
expected: a progress bar at once, in a window that keeps working
actual: the window did not answer while it read the whole archive: 1.5 seconds for 185 MB, about 18 for a program of 3 GB
evidence: tools/test_download_apps.py
fixed in: 67909d3

## B112 [low] [fixed] The disk of a virtual machine became much bigger when you copied it to another drive
case: FIL-40   screen: Files, copy or move to another drive   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Copy a disk image with empty parts (400 MB with 4 MB in it) to a second drive with btrfs or ext4
expected: The copy takes 4 MB there, as with cp
actual: The empty parts were written out in full: the copy took 400 MB, and a large one did not fit on the drive
evidence: tools/test_files.py, tools/test_start_data.py
fixed in: f6dd189

## B113 [medium] [fixed] A photo that you changed kept its old picture in Files
case: FIL-41   screen: Files and the file chooser, tiles   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: open a folder with a photo in Files, crop or turn the photo in Photos, look at the folder again
expected: the tile shows the changed photo
actual: the old picture stays until you go to another folder and back
evidence: tools/test_files.py
fixed in: 426cd22

## B114 [low] [fixed] A photo with a # or a ? in its name gave an empty desktop
case: FIL-42   screen: Settings, wallpaper; Desktop   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Choose a photo named 'Sunset #2.png' or 'What a view?.png' as wallpaper in Settings
expected: The photo is on the desktop
actual: Settings said that it worked, but the desktop showed no picture, only the plain colour
evidence: tools/test_shell.py
fixed in: e87f9bc

## B115 [low] [fixed] A document of 300 kB could make Files use 600 MB or more (security)
case: FIL-43   screen: Files, thumbnails of documents   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Put an .odt of 300 kB in Downloads whose own thumbnail unpacks to 300 MB, and open Downloads in Files
expected: The document gets a thumbnail or the ordinary icon, and the memory stays as it was
actual: Opening the folder unpacked all of it: 604 MB for one document, and without a limit for a larger one
evidence: tools/test_files.py
fixed in: 82d2dfc

## B116 [low] [fixed] Disks showed the health of the drive that was in the port before
case: FIL-44   screen: Disks, health   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Open Disks with a failing external drive, put another drive in the same port and press Refresh
expected: The card of the new drive shows its own health
actual: It showed the health, temperature and hours of the old drive ('Failing'), and Refresh never read a health again; after a full report the coloured word could still say 'Healthy' next to 'Failing'
evidence: tools/test_disks.py
fixed in: 6b32814

## B117 [low] [fixed] Files and folders with a % in their name had a general icon on the desktop
case: FIL-45   screen: Desktop   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Put the starter of the game '100% Orange Juice' or a folder named '50% off' on the desktop
expected: The icon of the game, and a folder
actual: Both got the icon of an unknown document, because the shell looked for a file named '100%25 Orange Juice.desktop'
evidence: tools/test_shell.py, tools/test_shell_dbus.sh
fixed in: e4b06e7

## B118 [low] [fixed] Paste was offered for a broken shortcut and did nothing
case: FIL-46   screen: Files, Paste   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Copy a shortcut whose target is gone, go to another folder and choose Paste
expected: The shortcut is copied to that folder
actual: Nothing happened and nothing was said, although Paste could be chosen
evidence: tools/test_files.py
fixed in: 0d74cbf

## B119 [high] [fixed] Empty trash deleted all files on a cloud or network drive
case: FIL-47   screen: Files, Delete and Empty trash   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: have a cloud or network drive open in your home folder (rclone on ~/Cloud/OneDrive, sshfs, a NAS), delete the folder around it, then empty the trash
expected: the folder is not deleted, with the reason; nothing on the cloud drive is touched
actual: the open drive moved into the trash with the folder, and Empty trash deleted every file on the drive itself
evidence: tools/test_files.py
fixed in: 3a6fd60 ce34e59

## B120 [medium] [fixed] One name that the drive cannot have, and nothing was extracted
case: FIL-48   screen: Archives, Extract all   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: extract a zip from Windows with one file name of 140 Russian letters, or an archive with 'What now?.pdf' to an exFAT stick
expected: all other files are extracted, and Archives names the one that could not be stored
actual: nothing was extracted at all, and the reason was untrue: 'damaged or not fully downloaded' or 'Nothing can be put in that folder'
evidence: tools/test_uitpakken.py
fixed in: 5e1feff

## B121 [medium] [fixed] Stop in Quarantine did not stop a Flatpak app when the activity log was off
case: FIL-49   screen: Quarantine, Stop   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: open a Flatpak app in quarantine with the activity log off, press Stop
expected: the app is gone
actual: the window said 'Stopped' and the app went on, also after Throw away
evidence: tools/test_quarantaine.py
fixed in: 878959a

## B122 [medium] [fixed] Moving photos from a locked SD card said "0 of 3 moved" while all of them had arrived
case: FIL-50   screen: Files, cut and paste from an SD card or a CD   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: cut three photos on an SD card with its lock on, or on a CD, and paste them in Pictures
expected: Files says that the photos were copied and that the originals are still on the card
actual: "Not everything worked: 0 of 3 moved, 3 not", while all three were in Pictures; doing it again gave everything twice
evidence: tools/test_files.py
fixed in: 6924b8e

## B123 [medium] [fixed] On a CD or locked card Archives said 'Choose another folder' but offered no way to do so
case: FIL-51   screen: Archives, Extract all from Files   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: put an archive on a card, lock the card, right-click the archive in Files, Extract all
expected: Archives asks where the new folder should go
actual: a message to choose another folder, in a window with only a Close button; the same for Compress to zip
evidence: tools/test_uitpakken.py
fixed in: 459aad1

## B124 [low] [fixed] Compress left shortcuts to folders out without a word
case: FIL-52   screen: Archives, Compress to zip   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: compress a folder that has a shortcut to another folder in it
expected: the window names the shortcut that is not in the zip
actual: the window only said 'Done'; Compress on the shortcut itself said that the new zip is not an archive BugOS can open
evidence: tools/test_uitpakken.py
fixed in: e26583e

## B125 [low] [fixed] The hidden rest of an install or zip that was cut off stayed for ever
case: FIL-53   screen: Install app window; Archives, Compress to zip   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: switch the computer off while it installs a downloaded program or compresses a folder; do the same again later
expected: the rest of the first try is gone
actual: a hidden folder or file stayed, up to the full size (32 and 30 MB in the test), and nothing ever removed it
evidence: tools/test_download_apps.py, tools/test_uitpakken.py
fixed in: b376706

## B126 [medium] [fixed] A second copy broke off a move that had been running for a day
case: FIL-54   screen: Files, move or copy a lot to a slow drive   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: move a very large folder to a USB drive or a NAS, so that it takes more than a day; copy one small file to the same drive from another window in the meantime
expected: both finish
actual: the second copy deleted the hidden folder of the first as "a half copy of yesterday"; the move stopped, or went on and then deleted originals that had no copy
evidence: tools/test_files.py
fixed in: 304834a

## B127 [medium] [fixed] Stop at Extract all also deleted your own work in the new folder
case: FIL-55   screen: Archives, Extract all   build: 00b0038   browser: BugOS apps on a test machine (Qt 6.12, offscreen)
steps: extract a big archive, open the new folder while it is busy and save a file in it, then press Stop
expected: what came out of the archive goes away, your own file stays
actual: the whole folder was deleted for good with your file in it, not to the trash; the same when the archive was damaged near its end, or when you pressed Cancel at the password while another window had extracted the same archive
evidence: tools/test_uitpakken.py
fixed in: 381f42e

## B128 [medium] [fixed] A Windows program in an archive could look like a PDF
case: FIL-56   screen: Archives, the list of files (also Files, the file chooser and the desktop)   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a zip with 'Invoice_<U+202E>fdp.exe' in it (an invisible character that turns the rest of the name around), double-click it
expected: a name that shows that it is a program
actual: 'Invoice_exe.pdf' with the icon of a document, and the program started
evidence: tools/test_uitpakken.py, tools/test_files.py, tools/test_shell.py
fixed in: b120da8 d00d688 dbd0630

## B129 [low] [fixed] Undo of a copy on a USB stick also deleted for good what you had changed or made there since
case: FIL-57   screen: Files, Undo (Ctrl+Z) after a copy to a stick   build: 00b0038   browser: BugOS source (Qt 6.12, offscreen)
steps: Copy a folder to a USB stick, change a document in the copy and add a new one, press Ctrl+Z in the same window and choose Delete
expected: The changed and the new document stay, or the question says that they go too
actual: The whole copy was deleted for good, with the changed and the new document; the question only said that the originals stay
evidence: tools/test_files.py
fixed in: 51bd64c

## B130 [low] [fixed] Delete on the desktop failed without a word
case: FIL-58   screen: Desktop, right-click menu   build: 00b0038   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Right-click a folder on the desktop that came from a CD (it is read-only) and choose Delete
expected: The folder goes to the trash, or a message says why not
actual: The folder stayed and nothing was said (the same bug as B205, fixed there)
evidence: tools/test_start_data.py and tools/test_shell.py "B205"
fixed in: a856868

## B131 [medium] [fixed] Updates says that a previous version is kept when there is none
case: V-18   screen: Settings, Updates, a new installation   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: open Updates on a computer that was just installed
expected: no "Go back" without a version to go back to
actual: "Previous version kept. You can always go back"; only after a click: "There is no older version to go back to."
evidence: tools/test_os_settings.py
fixed in: a40ee31

## B132 [medium] [fixed] A Settings page this computer does not have opens Home, or nothing
case: V-19   screen: Settings, opened from another app or Start   build: 0a48864   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: run "bugos-settings headset" without a headset, once with Settings closed and once with Settings open
expected: the page that comes instead (Bluetooth)
actual: closed: Home opens; open: nothing happens. The same for Console mode, Battery usage, Mobile devices, Controllers and Lighting
evidence: tools/test_settings.py
fixed in: 62cab01

## B133 [medium] [fixed] An empty Bluetooth page on a computer without Bluetooth
case: V-20   screen: Settings, Devices, Bluetooth   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: open Bluetooth on a computer without a Bluetooth adapter
expected: the page is not there (a setting the hardware does not have is not shown)
actual: a title with "Click a device to connect" and nothing under it
evidence: tools/test_os_settings.py
fixed in: 1e6a700

## B134 [low] [fixed] A PC shows a battery, a laptop lid and Bluetooth it does not have for a moment
case: V-21   screen: Settings, Power, Display, Home, Wi-Fi and Controllers   build: 0a48864   browser: BugOS 2026.12.21 (virtual machine)
steps: open these pages on a desktop PC
expected: only what this computer has, from the first moment
actual: rows for a battery, the lid, "Brightness 70%" and Wi-Fi networks are drawn first and go away when everything is read
evidence: tools/test_os_settings.py
fixed in: 629cc6c 1648194

## B135 [low] [fixed] Settings shows made-up values before the real ones
case: V-22   screen: Settings, Sound, Display, Headset, Updates, Graphics card   build: 0a48864f   browser: -
steps: open Settings > Sound (or Display, Headset, Updates, Graphics card) on a slow or busy computer and watch the first second
expected: a value that is not read yet is shown as unknown
actual: the sliders stood at 50%, 80% or 70% and Updates said "You choose when", until the real state came in
evidence: tools/test_os_settings.py, B135
fixed in: 43e6779

## B136 [high] [fixed] Settings said that your password was not changed, but it was
case: ACC-01   screen: Settings, Login and password, Change password   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: as an administrator, change your own password, and finish the window that asks for your password after more than 60 seconds
expected: Settings waits for that window, and then says that the password was changed
actual: after 60 seconds Settings said "That did not work. Was your current password right?", while the new password was set as soon as that window was answered
evidence: tools/test_native_account.py
fixed in: e33c0a0

## B137 [medium] [fixed] Settings froze for as long as the administrator's password window was open
case: ACC-02   screen: Settings, Login and password, Fingerprint   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose Make administrator, Set a new password, Add someone or a fingerprint, leave the password window open, and click in Settings
expected: Settings keeps drawing and reacting while the password window is open
actual: the whole Settings window stood still until the password window was answered: no clicks, no drawing, no close button
evidence: tools/test_native_account.py, tools/test_fingerprint.py
fixed in: d388052

## B138 [medium] [fixed] With a finger set up, you could not type your password for 30 seconds
case: ACC-03   screen: Administrator's password window   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set up a fingerprint, change something that needs an administrator, and type the password instead of using the finger
expected: finger or password, whichever comes first
actual: the password field stayed closed for 30 seconds, until the fingerprint reader gave up
evidence: tools/test_wachtwoord.py
fixed in: 188dda6

## B139 [medium] [fixed] With a finger set up, nobody told you that the password you typed was wrong
case: ACC-04   screen: Administrator's password window   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set up a fingerprint, and type a wrong password in the password window
expected: "That password is not right" stays long enough to read
actual: the line about the finger took its place at once, and after three fingers that did not match, the fingerprint error was given as the reason for the wrong password
evidence: tools/test_wachtwoord.py
fixed in: 2df32ee

## B140 [medium] [fixed] The fingerprint of a removed person was accepted for a new account with the same login name
case: ACC-05   screen: Settings, Login and password, Other people, Remove   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set up a finger for someone, remove that person, add a new person with the same login name, and use the old finger
expected: the fingerprints go with the account
actual: the old finger unlocked the screen of the new person and confirmed the administrator's questions
evidence: tools/test_native_account.py
fixed in: aa343a3

## B141 [medium] [fixed] A new account got the screen time limits of a removed child with the same login name
case: ACC-06   screen: Settings, Family   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: give a child limits, remove its account, and add a new account with the same login name
expected: the limits go with the account
actual: the new account, even an administrator, was a child at once with the old limits; until then Family showed a row for someone who did not exist
evidence: tools/test_family.py
fixed in: 6b123c5

## B142 [medium] [fixed] A child outside its screen time read "That password is not right"
case: ACC-07   screen: Sign-in screen   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: sign in as a child with the right password outside the allowed hours, or after the daily limit
expected: the sign-in screen says that there is no screen time now
actual: it said that the password was wrong and to try again
evidence: tools/test_sddm_thema.py, tools/test_family.py
fixed in: d6d880e

## B143 [medium] [fixed] A child who was made administrator kept the limits, and Family could not switch them off
case: ACC-08   screen: Settings, Login and password, Make administrator; Family   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: give a child limits, make it an administrator, and switch the limits off in Family
expected: an administrator has no screen time limits, and the question before it says that they go
actual: the new administrator was still locked out after the limit, and Family said "That did not work." without a reason
evidence: tools/test_family.py
fixed in: 03bdd95

## B144 [medium] [fixed] Choosing a time zone failed at random
case: ACC-09   screen: Settings, Date and time, Time zone   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose a time zone, and choose it again when it did not work
expected: every time zone in the list works every time
actual: up to 27 of 200 tries failed with "That did not work.", after you typed the password, and the same choice worked the next time
evidence: tools/test_os_system.sh
fixed in: 0abb3ac

## B145 [medium] [fixed] Setting up a finger gave up after 30 seconds while its password window was still open
case: ACC-10   screen: Settings, Login and password, Fingerprint   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set up a finger, and take more than 30 seconds for the password window
expected: the set-up waits for the password window
actual: after 30 seconds it said "Couldn't start the fingerprint reader.", although nothing was wrong with the reader
evidence: tools/test_fingerprint.py
fixed in: 75f4316

## B146 [medium] [fixed] A child always saw "Today 0 min" of screen time
case: ACC-11   screen: Settings, Family, opened by the child   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: use 1 h 35 min of 2 hours as a child, and open Settings, Family in that account
expected: no time that is not true: the child sees its limit and its hours
actual: the page said "Today 0 min of 2 h", however long the child had been on the computer
evidence: tools/test_family.py
fixed in: 5a45335

## B147 [medium] [fixed] After a little extra screen time the child was signed out at once, without a warning
case: ACC-12   screen: Settings, Family, Screen time; the session of the child   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: let the screen time run out, give 5 minutes or less extra, and let the child go on until the new end
expected: a warning, then the lock screen, and only after that the end of the session
actual: at the new end the session was ended at once, and open work was lost
evidence: tools/test_family.py
fixed in: da3ba35

## B148 [low] [fixed] With umask 077, Family-safe DNS did nothing and Android could not be set up again
case: ACC-13   screen: Settings, Family, Family-safe DNS; Android apps   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: as an administrator with umask 077, switch Family-safe DNS on, or remove Android and set it up again
expected: the filter works, and Android is ready
actual: the filter was not used and Settings showed Off, without an error; Android was downloaded (1 GB), and the window said every time that setting up did not work
evidence: tools/test_family.py, tools/test_android.py
fixed in: fa044ac

## B149 [low] [fixed] Settings said "Report saved" while the system logs you asked for were not in it
case: ACC-14   screen: Settings, Troubleshoot, Save report   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose Save report with Include system logs on, and close the window that asks for an administrator's password
expected: Settings says that the system logs are not in the report
actual: Settings only said "Report saved"; the log file in the report held one line, "Needs an administrator."
evidence: tools/test_report.py
fixed in: caeed16

## B150 [low] [fixed] Two repairs in Troubleshoot failed without a word
case: ACC-15   screen: Settings, Troubleshoot, Printer and Graphics card   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: press Start service (printing) or Reset to default (graphics card), and close the window that asks for the password
expected: Settings says that it did not work
actual: the button said "Working…", and then the check was as it was
evidence: tools/test_help.py
fixed in: 8729edc

## B151 [low] [fixed] A cancelled removal of a person switched off the automatic sign-in of that person
case: ACC-16   screen: Settings, Login and password, Other people, Remove   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: remove someone who signs in without a password, and close the second password window
expected: nothing changes
actual: Settings said "Nothing changed", but the computer asked for a password from the next start on
evidence: tools/test_native_account.py
fixed in: 9fa4648

## B152 [low] [fixed] Change name saved another name than Settings said, or failed without a reason
case: ACC-17   screen: Settings, Login and password, Change name   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: change your name to "Piet" with the quotation marks, or to a name with a colon
expected: the name as you typed it, or the reason why it cannot be used
actual: the quotation marks were gone while Settings said that you were called "Piet", and with a colon it only said "That did not work."
evidence: tools/test_native_account.py
fixed in: c0a7719

## B153 [low] [fixed] A screen reader did not say which password field you are in
case: ACC-18   screen: Settings, Login and password, Change password   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: switch on the screen reader, choose Change password and go through the fields with Tab
expected: the name of each field: Current password, New password, Once more
actual: Orca said "password text" three times, because the fields had no name
evidence: tools/test_accessible_names.py
fixed in: 4cac66a

## B154 [low] [fixed] Screen time limits could not be switched off while a day had From after To
case: ACC-19   screen: Settings, Family, Screen time   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set From later than To on a day, switch Limit screen time off and choose Save
expected: the limits are off
actual: Settings said "That did not work." and the old limits stayed on
evidence: tools/test_family.py
fixed in: 98d92fa

## B155 [low] [fixed] "Android has been removed" was said while a part of it was still there
case: ACC-20   screen: Android apps, Remove Android   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: remove Android while a program still uses a file of it
expected: Android is gone, or the app says that it did not work
actual: the app said "Android has been removed." while its folder stayed, and the next set-up without internet then said that Android was ready
evidence: tools/test_android.py
fixed in: 90c44ee

## B156 [medium] [fixed] After a parent typed the password once, the child could switch the limits off without one
case: ACC-21   screen: Settings, Family, opened by the child   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: as a parent, change the screen time in the child's Settings window, and switch Limit screen time off in the same window within five minutes
expected: every change asks for an administrator's password
actual: the limits went off without a question
evidence: tools/test_family.py
fixed in: 47056cb

## B157 [medium] [fixed] The last administrator could be made a standard user or removed
case: ACC-22   screen: Settings, Login and password, Other people   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: with two administrators, open Settings, make one of them a standard user somewhere else, and make the other one a standard user in the open page, or remove it
expected: the last administrator stays an administrator
actual: nobody was an administrator any more, so nothing on the computer could be changed
evidence: tools/test_native_account.py
fixed in: db41519

## B158 [low] [fixed] Reset of an Nvidia card said it worked while the card kept its overclock
case: ACC-23   screen: Settings, Graphics card, Reset   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: tune an Nvidia card and choose Reset at a moment that LACT refuses it
expected: Settings says that the card is not back to default yet
actual: Settings showed the defaults; the refusal was only in the journal
evidence: tools/test_gpu_tuning.py, tools/test_help.py
fixed in: aae780c

## B159 [low] [fixed] A cancelled switch to Console mode could leave a sign-in without a password behind
case: ACC-24   screen: Start menu, Switch to Console mode   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: switch to Console mode with unsaved work that stops the sign-out, go to another account within two minutes, and sign out there later
expected: the sign-in screen
actual: the computer signed in to the first account without a password
evidence: tools/test_console_mode.sh
fixed in: 67e6402

## B160 [low] [fixed] Phone Link was off, but its firewall ports stayed open without a word
case: ACC-25   screen: Settings, Mobile devices and Nearby sharing   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: switch Phone Link off and close the window that asks for a password
expected: Settings says that the firewall rule is still there
actual: the switch was off, ports 1714 to 1764 stayed open and Settings said nothing
evidence: tools/test_phone_link.py
fixed in: 428bcbc

## B161 [low] [fixed] "From now on you log in automatically", but the computer signed someone else in
case: ACC-26   screen: Settings, Login and password, Log in without a password   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: have one person switch on Start in Console mode, and another person Log in without a password; restart
expected: the last choice counts, and the switch is only on for the person who is signed in
actual: both switches were on, and the computer opened the account of the first person, in Console mode
evidence: tools/test_console_mode.sh, tools/test_settings.py, tools/test_os_settings.py
fixed in: ade19bd

## B162 [low] [fixed] The sign-in screen said 14:05 where the lock screen said 2:05 PM
case: ACC-27   screen: Sign-in screen   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: on a computer in the US, compare the clock on the sign-in screen with the one on the lock screen
expected: the same way to write the time and the date on both
actual: the sign-in screen said "14:05, Tuesday 22 December", the lock screen and the taskbar 2:05 PM
evidence: tools/test_sddm_thema.py
fixed in: bf22c42

## B163 [low] [fixed] With a finger set up, the password window showed an English line on a Dutch computer
case: ACC-28   screen: Administrator's password window   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set BugOS to Dutch, set up a finger, and change something that needs an administrator
expected: the line about the finger is in Dutch, like the rest of the window
actual: "Swipe your right index finger across the fingerprint reader", and later "Verification timed out"
evidence: tools/test_wachtwoord.py
fixed in: dae2ee3 bfb42c6

## B164 [low] [fixed] A child's refused switch to Console mode left a sign-in without a password behind
case: ACC-29   screen: Start menu, Switch to Console mode   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: switch to Console mode as a child in the last minute of the allowed hours; the next day someone else signs out
expected: the sign-in screen
actual: the refused sign-in stayed ready, and the computer opened the child's account without a password
evidence: tools/test_family.py, tools/test_console_mode.sh
fixed in: 62236ce

## B165 [high] [fixed] A child could switch its own screen time off with one command, without a password
case: ACC-30   screen: Settings, Family; a terminal in the child's account   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: as a child with a limit, tell the system in a terminal that the session is locked (busctl, SetLockedHint), and go on
expected: the time counts for as long as the screen is really in use
actual: no minute was counted any more, the limit never came, and nothing happened at the end of the allowed hours
evidence: tools/test_family.py
fixed in: 6f01f88

## B166 [medium] [fixed] Screen time in Console mode came without a warning, and ended the game one minute after the limit
case: ACC-31   screen: Console mode; Settings, Family   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: give a child a daily limit, and let it play in Console mode until the limit
expected: warnings before the limit, time to save the game, and a line in Settings about how the two go together
actual: no message appeared, the screen did not lock, and one minute after the limit the session ended with the game in it
evidence: tools/test_family.py, tools/test_console_mode.sh, tools/test_settings_dependencies.py
fixed in: 75641c5 fbccdfc

## B167 [high] [fixed] Automatic updates never happened on a computer that sleeps at night
case: SYS-01   screen: automatic updates, in the background   build: 00b0038   browser: BugOS image 44 (systemd 259, NetworkManager 1.56), container
steps: leave updates on automatic, let the computer sleep every night, wake it up in the morning (Wi-Fi connects a few seconds later)
expected: BugOS and the apps are updated as soon as there is a connection
actual: both updates started before Wi-Fi was back, were skipped or did nothing, and nothing tried again before the next night
evidence: tools/test_os_system.sh
fixed in: 52d0852

## B168 [high] [fixed] Two BugOS computers wrote over each other's backup, because both are called "bugos"
case: SYS-02   screen: Backup and Cloud backup   build: 00b0038   browser: BugOS image 44 (rclone 1.76, rsync 3.5), container
steps: make a backup on two BugOS computers to the same USB drive or the same OneDrive, with a file of the same name on both
expected: each computer has its own backup
actual: both used the folder "bugos"; the last backup replaced the files of the other computer, and both said that it went well
evidence: tools/test_backup.py, tools/test_cloud_backup.py
fixed in: ad2366d

## B169 [medium] [fixed] Phone Link was off, but a phone that was away at that moment came back fully connected
case: SYS-03   screen: Settings, Phone Link   build: 00b0038   browser: BugOS image 44 (KDE Connect 26.08), container
steps: turn Phone Link off while the phone is out of reach and Nearby sharing stays on, then bring the phone back
expected: the phone can only share files
actual: remote input, clipboard and notifications all worked again, while the switch said Off
evidence: tools/test_phone_link.py
fixed in: c011441

## B170 [medium] [fixed] The "Install BugOS" icon on the normal USB stick started the installer without internet
case: SYS-04   screen: live desktop, Install BugOS icon   build: 00b0038   browser: BugOS image 44 (NetworkManager 1.56), container
steps: start the normal USB stick without internet, close the welcome window, double-click Install BugOS on the desktop
expected: the welcome window says that BugOS needs the internet, and nothing starts
actual: the installer started; it changes the disk before it gets the software, and then it cannot go on
evidence: tools/test_native_installer.py
fixed in: 3c130f2

## B171 [medium] [fixed] An update was published as "latest" before it was signed
case: SYS-05   screen: GitHub Actions, BugOS bouwen   build: 00b0038   browser: the steps of build.yml with stand-ins for podman, skopeo and cosign
steps: let the signing step of the build fail, or run the build without the secret SIGNING_SECRET
expected: "latest" stays the last signed BugOS, and the build fails
actual: "latest" was already the new, unsigned image, which every computer refuses; without the secret the build was even green
evidence: tools/test_edges.py
fixed in: 2a4adbc

## B172 [medium] [fixed] A folder that was not there was left out of the backup, and nobody said so
case: SYS-06   screen: Backup and Cloud backup   build: 00b0038   browser: BugOS image 44 (rsync 3.5, rclone 1.76), container
steps: have Pictures on a second drive, make a backup while that drive is not open
expected: the backup says that Pictures did not go along
actual: Pictures was left out, and the window said that your files are safe
evidence: tools/test_backup.py, tools/test_cloud_backup.py, tools/test_os_apps.py
fixed in: 248c58b

## B173 [medium] [fixed] The daily cloud backup went over a phone hotspot
case: SYS-07   screen: Cloud backup, Every day by itself   build: 00b0038   browser: BugOS image 44 (NetworkManager 1.56, rclone 1.76), container
steps: turn the daily cloud backup on, connect the computer through your phone, wait for the daily run
expected: the backup waits for another connection, as the updates do
actual: all new photos and videos went over the data plan
evidence: tools/test_cloud_backup.py
fixed in: 2017828

## B174 [medium] [fixed] "Remove Android" left the data of the Android apps on the disk
case: SYS-08   screen: Android apps, Remove Android   build: 00b0038   browser: BugOS image 44 (Waydroid 1.6), container
steps: use an Android app, choose Remove Android, look in ~/.local/share/waydroid
expected: the apps and their data are gone, as BugOS says
actual: the data of the apps was still there, and came back when Android was set up again
evidence: tools/test_android.py
fixed in: 20cbbc7

## B175 [medium] [fixed] An app that Android refuses was reported as "Calculator is installed"
case: SYS-09   screen: Android apps, install an .apk   build: 00b0038   browser: BugOS image 44 (Waydroid 1.6), container
steps: while Android is not running, double-click the .apk of an app that is made only for phones
expected: BugOS says that installing did not work
actual: BugOS said that another app was installed, such as Calculator
evidence: tools/test_android.py
fixed in: 26a6543

## B176 [medium] [fixed] A Word, Excel or PowerPoint file opened in Archives as a list of XML files
case: SYS-10   screen: Files, open a file   build: 00b0038   browser: BugOS image 44 (KDE Frameworks 6.32, xdg-desktop-portal 1.22), container
steps: on a new BugOS without an office app, double-click a .docx, .xlsx, .pptx or .epub file
expected: BugOS asks which app to use and offers to look in the Store
actual: Archives showed the parts inside the document, as if it was broken; an .odt or .doc did nothing at all
evidence: tools/test_open_with.py, tools/test_image.sh
fixed in: a94da5c

## B177 [medium] [fixed] Settings said "Last checked: today", but nothing was checked
case: SYS-11   screen: Settings, Updates   build: 00b0038   browser: BugOS image 44 (systemd 259), container
steps: let the nightly update start without a network connection, then open Settings, Updates
expected: "Last checked" is the last time that BugOS really looked for updates
actual: it was the time at which the timer went off, also when the update was skipped or failed
evidence: tools/test_update_progress.py
fixed in: f05c344

## B178 [medium] [fixed] Sending a file to your phone stayed at "Sending… 0%" for ever
case: SYS-12   screen: Share, a phone   build: 00b0038   browser: BugOS image 44 (KDE Connect 26.08, KIO 6.32), container
steps: right-click a photo, Share, Send to your phone
expected: progress and a Cancel button, and then "Sent"
actual: the phone had the file, but the window stayed at "Sending… 0%"
evidence: tools/test_phone_link.py
fixed in: 0f4294b

## B179 [low] [fixed] Stop during a restore from the cloud left half a file in Documents, and the next backup took it along
case: SYS-13   screen: Cloud backup, Restore, Stop   build: 00b0038   browser: BugOS image 44 (rclone 1.76), container
steps: put your files back from the cloud, press Stop while a big file is coming in, and look in that folder
expected: the half file is cleaned up, and your folder has only whole files
actual: a file such as song.wav.9b07d1fc.partial stayed next to your own files, and the next cloud backup uploaded it
evidence: tools/test_cloud_backup.py
fixed in: 1f5cd9c

## B180 [low] [fixed] "Restore one file" gave a link back under the name of the file it points to, so it pointed to itself
case: SYS-14   screen: Backup, Restore one file   build: 00b0038   browser: BugOS image 44 (rsync 3.5), container
steps: make a backup with a link 'latest invoice' to 'invoice 2026.txt', choose the link in Restore one file, then the invoice itself
expected: 'latest invoice' is back as a link that opens the invoice, and 'invoice 2026.txt' is back under its own name
actual: the link came back as 'invoice 2026.txt', pointed to itself and did not open; the real file became 'invoice 2026 (2).txt'
evidence: tools/test_backup.py
fixed in: 132a1ae

## B181 [low] [fixed] A typing error in BUGOS_SCOPE_RENDER kept every game from starting
case: SYS-15   screen: Steam, a game that starts with bugos-scope   build: 00b0038   browser: BugOS image 44 (Python 3.14), container
steps: put BUGOS_SCOPE_RENDER=67 (without %) in ~/.config/environment.d as docs/GAME_MODE.md says, sign in again and start a game
expected: the wrong setting is ignored and the game starts
actual: bugos-scope stopped with exit 2, so no game started any more, and nothing told you why
evidence: tools/test_gaming.py
fixed in: d94d5ae

## B182 [low] [fixed] The cloud backup took a word in the name of a file for the reason why it failed
case: SYS-16   screen: Cloud backup, daily backup   build: 00b0038   browser: BugOS image 44 (rclone 1.76), container
steps: have one file in Documents that you may not read, called 'Disk quota 2026.xlsx', and let the cloud backup run
expected: BugOS says that this file could not be read
actual: it said "Your Google Drive is full"; with '401(k) statement.pdf' it said "Sign in again"
evidence: tools/test_cloud_backup.py
fixed in: 2f2fab8

## B183 [low] [fixed] A full disk was told as "Android would not install" the app, and a broken connection as "damaged or changed"
case: SYS-17   screen: Store, Android apps, Install   build: 00b0038   browser: BugOS image 44 (Python 3.14), container
steps: install an Android app from the Store with too little room on the disk; and once more while the connection breaks half-way
expected: the Store says that your computer is full, and the second time that the download did not work
actual: the Store said "Android would not install AntennaPod", and "damaged or changed" for the broken connection
evidence: tools/test_android.py
fixed in: 89ac5bc

## B184 [medium] [fixed] The ISO on the website could be the start of an old ISO with the end of a new one
case: iso.yml, upload to the web host   screen: website, Download (.iso)   build: 00b0038   browser: lftp 4.9.2 (read in its source), stand-in for the web host
steps: stop an ISO upload half-way (or let it fail), then let iso.yml build and upload the next ISO
expected: the download is the new ISO, and its checksum is right
actual: the upload went on in the part of the old ISO that was still there; the job was green, but the download was broken
evidence: tools/test_edges.py
fixed in: 32924aa

## B185 [medium] [fixed] The installer said "nothing on your computer was changed" when the disk was already erased
case: iso_live, error screen (%onerror)   screen: installing from the USB stick, the screen after an error   build: 00b0038   browser: Anaconda (read in its source), stand-in for the screen
steps: press Install on the last page and let it fail before BugOS is copied, for example because the connection drops
expected: the screen says that the disk may be erased
actual: "If this happened before copying started, nothing on your computer was changed", while the disk is erased before the copying
evidence: tools/test_native_installer.py
fixed in: 7ab6922

## B186 [low] [fixed] Every file that came back from an exFAT drive, or came from Windows, was marked as a program
case: backup, restore from exFAT or NTFS   screen: Backup, Restore; BugOS Switch   build: 00b0038   browser: BugOS image 44 (rsync 3.5), container, files with mode 0755 in place of an exFAT drive
steps: make a backup on an exFAT USB drive, restore it, and look at the permissions of your files
expected: a photo or a letter is not a program
actual: every file was executable (0755), because exFAT shows all files that way and the restore copied it
evidence: tools/test_backup.py, tools/test_switch_slimmer.py
fixed in: e3ac273

## B187 [medium] [fixed] The screen time timer ran every minute on every computer, also without a child
case: VM-01   screen: Settings, Family; the system journal   build: 629cc6c   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: use a computer on which no account is a child, and look in the journal
expected: nothing runs for Family while there is no child
actual: a helper started every minute, with four lines in the journal each time, and kept an idle laptop from resting
evidence: tools/test_family.py
fixed in: 16ea58d

## B188 [high] [fixed] No password field on the sign-in screen after the monitor went off and on again
case: QML-01   screen: Sign-in screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: start the computer, stay at the sign-in screen, switch the only monitor off and on again (or take the laptop out of its dock, or switch the TV on after the computer)
expected: the clock, the password field and the power buttons are there
actual: only the wallpaper: you could not sign in, only turn the computer off with its button
evidence: tools/test_sddm_thema.py (two monitors)
fixed in: 910ef0b

## B189 [high] [fixed] No key did anything on the lock screen, and letters of the password got lost
case: QML-02   screen: Lock screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: lock the computer (Windows key + L), press a key, type the password
expected: the first key shows the password field and every letter you type arrives
actual: no key did anything until you clicked with the mouse; after Escape the first letters were lost (geheim123 arrived as gheim123)
evidence: tools/test_lockscreen.py
fixed in: bc145a2

## B190 [high] [fixed] With two monitors Start, the quick menu, the calendar and notifications opened on the wrong one
case: QML-03   screen: Taskbar, two monitors   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: connect two monitors, click Start, the quick menu or the clock on the taskbar of the right one
expected: the menu opens on the monitor where you clicked, a notification on the main one
actual: everything opened on the monitor at the top left
evidence: tools/test_shell.py (two monitors)
fixed in: 03127e1

## B191 [high] [fixed] An open program stayed behind when you started it again or clicked its notification or tray icon
case: QML-04   screen: Start, notifications, tray   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open a chat program, put the browser in front of it, then start it again from Start, click its notification or click its tray icon
expected: the window of the program comes to the front
actual: nothing you could see happened, the window stayed behind the browser
evidence: opdracht-test, meldingen-test and systeemvak-test (tools/test_shell_dbus.sh), tools/test_shell.py
fixed in: 1de9382

## B192 [medium] [fixed] Make main screen did nothing for Start, notifications and the tray
case: QML-05   screen: Settings, Display   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: with two monitors: Settings, Display, choose the other one, Make main screen, press the Windows key
expected: Start, the notifications, the tray and the bell are on the monitor you chose
actual: they stayed on the monitor that the graphics card lists first, also after signing in again
evidence: outputorder-test (tools/test_shell_dbus.sh)
fixed in: 0658b51

## B193 [medium] [fixed] After a menu of the taskbar the keyboard did not go back to your program or game
case: QML-06   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: type in a program, click the clock, press Escape and type on; or in a full-screen game: Windows key, Escape
expected: what you type arrives in the program or the game again
actual: the taskbar kept the keyboard: letters went nowhere, and the game heard no key until you clicked in it
evidence: tools/test_shell.py, tools/test_taskbar.py
fixed in: 0eda3dd

## B194 [medium] [fixed] With two monitors the password field on the sign-in screen did not have the keyboard
case: QML-07   screen: Sign-in screen, two monitors   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: start a computer with two monitors and type your password
expected: the letters arrive in the password field
actual: nothing happened until you clicked in the field: the keyboard was on the empty monitor
evidence: tools/test_sddm_thema.py (two monitors)
fixed in: 7aa6705

## B195 [medium] [fixed] No notifications any more after a monitor with a notification went away
case: QML-08   screen: Notifications, two monitors   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: leave an urgent notification on the screen, switch that monitor off or unplug the dock, let a program send another one
expected: the notifications are on a monitor that is left
actual: no notification of any program was shown until you signed in again
evidence: tools/test_shell.py
fixed in: 892f403

## B196 [medium] [fixed] The taskbar did not show that a window asks for attention
case: QML-09   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: let a program behind another window ask for attention (a chat message, a link that opens in the browser behind)
expected: its button on the taskbar is marked, as in Windows
actual: the button looked the same as before
evidence: tools/test_taskbar.py
fixed in: 5cb5869

## B197 [medium] [fixed] One small swipe on the touchpad over the quick menu button set the volume to about 90 to 100 %
case: QML-10   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: put the pointer on the quick menu button of a laptop and swipe a little up with two fingers
expected: the volume goes up one step for the distance of one notch of a mouse wheel
actual: every small touchpad event was a whole step: from 55 % to about 95 % in one swipe
evidence: tools/test_shell.py
fixed in: 1a3b4da

## B198 [medium] [fixed] The calendar kept marking an old day as today
case: QML-11   screen: Calendar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open the calendar, let the computer sleep until the next day, open the calendar again
expected: the red circle is on the day that the clock shows
actual: it stayed on the day you signed in, until the month changed
evidence: tools/test_shell.py
fixed in: ba25bc2

## B199 [medium] [fixed] After a fingerprint the Unlock button on the lock screen only worked with the mouse
case: QML-12   screen: Lock screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: lock the computer, use your finger (no password asked), press Enter or space on the Unlock button
expected: the computer unlocks
actual: the button did not have the keyboard and did not react to it, nor to a screen reader
evidence: tools/test_lockscreen.py
fixed in: 4bf71a8

## B200 [medium] [fixed] A song title was shown as HTML and could load a picture from the internet
case: QML-13   screen: Quick menu, Start   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: play something whose title is <b>x</b><img src=http://...> and open the quick menu
expected: the title is shown as it is
actual: the tags were carried out, and the address was fetched as soon as the menu opened
evidence: tools/test_quickmenu.py, tools/test_menus.py
fixed in: 46cb677

## B201 [medium] [fixed] Internet over a SIM card or a phone over Bluetooth was shown as no internet
case: QML-14   screen: Taskbar, quick menu   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: use a laptop with a SIM card, or a phone over Bluetooth, for the internet and look at the taskbar
expected: a sign that there is internet
actual: the crossed-out icon and No internet, while everything worked
evidence: tools/test_start_data.py
fixed in: b8113f6

## B202 [medium] [fixed] A Windows program could not be pinned
case: QML-15   screen: Start, taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: install a Windows program whose shortcut has a space in its name (7-Zip File Manager), right-click it in Start, Pin to Start
expected: the program is pinned, also after signing in again
actual: nothing happened, and a pin on the taskbar disappeared again
evidence: tools/test_start_data.py, tools/test_shell.py
fixed in: 714dce3

## B203 [medium] [fixed] The calendar and the notification centre could not be used with the keyboard or a screen reader
case: QML-16   screen: Calendar, notification centre   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open the clock's panel and use Tab, Enter and the arrows, or a screen reader
expected: Tab goes along Do not disturb, the notifications and Clear, and Enter presses them
actual: Tab reached nothing, and pressing a button with a screen reader did nothing
evidence: tools/test_shell.py
fixed in: 9e90d25 df43657

## B204 [medium] [fixed] Outside the Family hours the sign-in screen said that the right password is wrong (the same as B142)
case: QML-17   screen: Sign-in screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: give a child screen time until 20:00 and sign in as the child at 21:00 with the right password
expected: the screen says that you cannot sign in at this time
actual: it said That password is not right. Please try again.
evidence: tools/test_sddm_thema.py
fixed in: d6d880e

## B205 [medium] [fixed] A copy to the desktop or a Delete on the desktop that failed said nothing
case: QML-18   screen: Desktop   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: fill the disk, delete a big file on the desktop, or drag a file to the desktop
expected: a short message that it did not work
actual: the file stayed or did not come, without a word
evidence: tools/test_shell.py, tools/test_start_data.py
fixed in: a856868 79f9b25 71c4a9c

## B206 [medium] [fixed] Big letters did not reach the taskbar, notifications, the calendar, desktop icons and menus
case: QML-19   screen: The whole desktop   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Settings, Accessibility, Big letters on; look at the taskbar, open the calendar, let a program send a notification, press Alt+Tab
expected: the text on the desktop gets bigger, at once, like in the programs
actual: nothing on the desktop changed until you signed in again, and then only the taskbar and the start menu did: the calendar, notifications, volume bar, right-click menus, desktop icons, window previews, the window overview and the snap suggestions stayed small
evidence: tools/test_shell.py, tools/test_taskbar.py, tools/test_overview.py, tools/test_snap_assist.py, kdeglobaal-test
fixed in: 11d94e6 b797753

## B207 [medium] [fixed] With two monitors BugOS took the wrong one for the main screen, and the main screen moved to the other one
case: QML-20   screen: Settings, Display; Windows key + P; quick menu, Project   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: a laptop with a monitor that nobody changed yet: Windows key + P, Only screen 1, and then Extend; and Settings, Display, Make main screen on the other one
expected: the main screen stays the main screen, and Make main screen works at once
actual: after Extend the taskbar and the desktop were on the other monitor; Settings marked the wrong monitor and refused Make main screen the first time; PC screen only in the quick menu switched the main screen off instead of the other one
evidence: tools/test_native_sound_display.py, tools/test_shell.py, tools/test_start_data.py, tools/test_gaming.py
fixed in: 4d599ab

## B208 [medium] [fixed] The Do not disturb bell was missing after signing in, and stayed when Do not disturb had ended
case: QML-21   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: turn Do not disturb on, sign out and in again and look at the clock; or let its time end
expected: the crossed-out bell is there exactly as long as Do not disturb is on
actual: it only changed when you opened the quick menu or the notifications
evidence: tools/test_start_data.py, tools/test_shell.py, shell/test/meldingen_test.cpp
fixed in: 41a77cb

## B209 [medium] [fixed] The sign-in screen never said that Caps Lock is on
case: QML-22   screen: Sign-in screen, lock screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: press Caps Lock at the sign-in screen and type your password
expected: a line under the field says that Caps Lock is on
actual: no line at all, only that the password is not right
evidence: tools/test_sddm_thema.py, tools/test_lockscreen.py
fixed in: 6a0e938

## B210 [medium] [fixed] The icons on the desktop only worked with the mouse
case: QML-23   screen: Desktop   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: click an icon on the desktop and press an arrow key, Enter or Delete
expected: another icon is selected, the file opens, the file goes to the bin
actual: nothing happened, and a screen reader could not press an icon
evidence: tools/test_shell.py
fixed in: ce41237

## B211 [medium] [fixed] Quick menu: the keyboard stayed on a hidden button when you opened a list and went back
case: QML-24   screen: Quick menu   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open the quick menu, go to the arrow of the sound output with Tab, press Enter, then go Back
expected: the keyboard is in the list, and afterwards on the button you came from
actual: it stayed on a button you could not see any more
evidence: tools/test_quickmenu.py
fixed in: eb26c85

## B212 [medium] [fixed] Start did not find 22 of the 39 Settings pages by their name
case: QML-25   screen: Start   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open Start and type privacy, startup or multitasking
expected: the page of Settings with that name
actual: Nothing found. Try another word.
evidence: tools/test_settings_search.py, tools/test_start_data.py
fixed in: a9db2e4

## B213 [low] [fixed] The notification centre jumped to the top when a notification came or went
case: QML-26   screen: Notification centre   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: scroll down in a long list of notifications and clear one
expected: the list stays where you are
actual: it jumped back to the top every time
evidence: tools/test_shell.py
fixed in: 8ead3a5

## B214 [low] [fixed] A menu higher than the screen did not follow the arrow keys
case: QML-27   screen: Menus   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open a tray menu with more rows than fit on the screen and press the down arrow
expected: the marked row stays in view
actual: it went out of view, and Enter opened something you could not see
evidence: tools/test_shell.py
fixed in: 228299f bb2d9eb

## B215 [low] [fixed] The overview: no No open windows, and the arrows failed when everything was minimized
case: QML-28   screen: Overview   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: close all windows and press Windows key + Tab; minimize all windows and press the down arrow
expected: the text No open windows; the arrows work
actual: an empty screen, and the arrows did nothing
evidence: tools/test_overview.py
fixed in: 0bf4ef2 bb2d9eb

## B216 [low] [fixed] A long name or six accounts pushed the password field out of the middle
case: QML-29   screen: Sign-in screen, lock screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: make six accounts, or one with a name of 33 letters, and look at the sign-in screen
expected: the password field stays in the middle and a long name ends in ...
actual: the field was 24 to 122 pixels off, with a very long name its button was off the screen
evidence: tools/test_sddm_thema.py, tools/test_lockscreen.py
fixed in: 723f913

## B217 [low] [fixed] Several notifications did not fit on a small screen
case: QML-30   screen: Notifications   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: let programs send five notifications with buttons on a screen of 1366x768
expected: every card you see is whole, the most urgent one first
actual: the oldest two were above the top of the screen, also an urgent one
evidence: tools/test_shell.py
fixed in: 7649853

## B218 [low] [fixed] Start and the notification centre stuck out of a very small or narrow screen
case: QML-31   screen: Start, notification centre   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: set 1280x720 to 150 %, or turn a tablet to 540 pixels wide, and open Start and the notifications
expected: both fit on the screen
actual: the top of the notifications and the sides of Start were cut off
evidence: tools/test_shell.py
fixed in: 66815d8

## B219 [low] [fixed] Shut down and Log out fell off a narrow screen
case: QML-32   screen: Shut down   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: turn the monitor (1080x1920 at 150 %) and press Ctrl+Alt+Delete
expected: all the choices are on the screen
actual: the outer buttons were partly or wholly off the screen
evidence: tools/test_logout.py
fixed in: 0fbccc8

## B220 [low] [fixed] Windows key + P: More display settings could not be reached with the keyboard
case: QML-33   screen: Windows key + P   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: press Windows key + P, then Tab
expected: Tab also goes to More display settings, and a screen reader says which tile is marked
actual: only the four tiles could be reached, and the marked one had no name
evidence: tools/test_shell.py
fixed in: ad7d8d3

## B221 [low] [fixed] Sort icons by name put Zebra before apple and 10 before 2
case: QML-34   screen: Desktop   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: put apple, Zebra, 2 and 10 on the desktop, right-click, Sort icons by name
expected: 2, 10, apple, Zebra
actual: 10, 2, Zebra, apple
evidence: tools/test_shell.py
fixed in: 54c9fa5

## B222 [low] [fixed] A folder with a % in its name had the icon of an unknown file
case: QML-35   screen: Desktop   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: make a folder named 100% done on the desktop
expected: the icon of a folder
actual: the icon of an unknown file
evidence: tools/test_shell_dbus.sh
fixed in: e4b06e7

## B223 [low] [fixed] A taskbar button could stay faded and small
case: QML-36   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open an app that shows a start window for a moment
expected: its button is as clear and big as the others
actual: it could stay at about a third of its colour and 80 % of its size
evidence: tools/test_taskbar.py
fixed in: 9e03a3e

## B224 [low] [fixed] Lock and sign-in screen: a screen reader did not get the error, and could not press Show password
case: QML-37   screen: Lock screen, sign-in screen   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: type a wrong password with a screen reader on, and press Show password
expected: it reads the error, and the button works
actual: it read an alert without words, and the button could not be pressed
evidence: tools/test_lockscreen.py, tools/test_sddm_thema.py
fixed in: b0dd44c

## B225 [low] [fixed] One button per window: a screen reader heard the same name for each
case: QML-38   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Settings, Taskbar, one button per window; open three documents and go along the taskbar with a screen reader
expected: it reads the title of each window
actual: it read the name of the program three times
evidence: tools/test_taskbar.py
fixed in: 04fd86e

## B226 [low] [fixed] 24-hour time on notifications, and dates as Tuesday 22 December, in US English
case: QML-39   screen: Notifications, lock screen, taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: use US English, look at the time of a notification and at the date on the lock screen and on the clock
expected: 2:05 PM, and Tuesday, December 22
actual: 14:05, and Tuesday 22 December
evidence: meldingen-test (tools/test_shell_dbus.sh), tools/test_lockscreen.py, tools/test_shell.py
fixed in: de21815

## B227 [low] [fixed] The lock screen and the overview still faded with animation effects off
case: QML-40   screen: Lock screen, overview, shut down   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Settings, Accessibility, Animation effects off; lock the computer, press Windows key + Tab
expected: everything is there at once
actual: these screens still faded and moved
evidence: tools/test_lockscreen.py, tools/test_overview.py, tools/test_logout.py
fixed in: 18f45e0

## B228 [low] [fixed] The menu of a tray icon did not open with the keyboard
case: QML-41   screen: Taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: go to a tray icon with Tab and press the Menu key or Shift+F10
expected: its menu opens
actual: nothing happened
evidence: tools/test_shell.py
fixed in: 94ebbcd

## B229 [low] [fixed] A screen reader read out the markup of a notification
case: QML-42   screen: Notifications   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: let a program send Fish &amp; chips from <b>Anna</b> with a screen reader on
expected: Fish & chips from Anna
actual: it also read the codes
evidence: tools/test_shell.py
fixed in: dde9e19

## B230 [medium] [fixed] White text on a light accent in three of the four contrast themes
case: QML-43   screen: Quick menu, calendar, taskbar   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Settings, Accessibility, Contrast themes, Aquatic; open the quick menu and the calendar
expected: dark text on the light accent
actual: white on a light colour (1.4 to 1): the name of every button that is on could not be read
evidence: tools/test_shell.py, tools/test_taskbar.py, tools/test_shell_dbus.sh
fixed in: ec007fd

## B231 [medium] [fixed] The taskbar says "no internet" and loses its sound icon on a busy computer
case: VM-02   screen: taskbar, quick menu   build: 0a48864f   browser: -
steps: use a connected computer that is so busy that nmcli and wpctl need more than five seconds to answer
expected: the icons of the network and the sound stay as they were
actual: the taskbar showed the no-internet icon and the sound icon disappeared until a later reading, while both worked
evidence: tools/test_start_data.py and tools/test_shell.py, "not read in time"; seen in the virtual machine
fixed in: 2c5f2d1 6b6b377

## B232 [medium] [fixed] Closing the last window from its preview shows a card for every app on the taskbar
case: VM-03   screen: taskbar, window preview   build: 0a48864f   browser: -
steps: open Files (a pinned app), hold the mouse over its button until the preview comes, close the window with the X on its card
expected: the preview goes away
actual: the preview stayed and showed a card for every app on the taskbar (Files, Store, Settings), open or not
evidence: tools/test_taskbar.py, B232; seen in the virtual machine
fixed in: 53bafc8

## B233 [low] [fixed] Ctrl+C does nothing in a Terminal that was opened from a window started by a script
case: C-01   screen: Terminal   build: 0a48864f   browser: -
steps: open a Windows program that fails, choose the button that opens its folder in Files, choose Open in Terminal, type sleep 30, press Ctrl+C
expected: the command stops
actual: nothing happens: the shell and its commands ignore Ctrl+C, because the window that opened the Terminal does
evidence: tools/test_terminal.py "started by a program that ignores Ctrl+C"
fixed in: f2b92e0

## B234 [low] [fixed] The website downloads the light pictures on a dark computer, and pictures nobody has scrolled to
case: F01-X6, F01-X7, F01-X8   screen: / and /nl.html   build: 0a48864f   browser: Chromium
steps: open the page on a computer in dark mode and look at the network list; then without JavaScript; then go offline and press Dark or Light
expected: only the pictures that you get to see, in the colour of your computer
actual: 19 pictures (1318 KB) before anyone scrolled, 8 of them light; without JavaScript every picture stayed light; offline the pictures disappeared after a click on the button
evidence: e2e/level5.spec.ts; after the fix 3 pictures (360 KB) in light and in dark
fixed in: 83568d2

## B235 [medium] [fixed] Search in Start put a single setting before the app with that name
case: QML-44   screen: Start   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: install the app Chat (or Firefox), press the Windows key, type chat (or firefox) and press Enter
expected: the app opens
actual: Settings opened on Chat mix (on Firefox diagnostic data); store, camera and steam also opened something else
evidence: tools/test_menus.py
fixed in: 49ef2e1

## B236 [medium] [fixed] On a narrow phone the Menu button and the download cards run off the screen of the website
case: F01-X9   screen: / and /nl.html   build: 0a48864f   browser: Chromium, 320 to 375 px and 900 to 1000 px wide
steps: open /nl.html at 360 px wide (most Android phones), look at the Menu button, scroll to Download
expected: every button and every text is on the screen
actual: Menu runs from 288 to 369 px and the text of the download cards to 376 px; at 320 px half of Menu is gone in both languages; at 1000 px the Nvidia download button runs to 1027 px; from 900 to 1000 px the menu is on two or three lines
evidence: e2e/level5.spec.ts, 11 of 14 widths failed
fixed in: 8e6ee33

## B237 [low] [fixed] A compressed image of a drive opens as an empty archive
case: L5-archives   screen: Archives   build: 0a48864f   browser: -
steps: download an image for a Raspberry Pi (.img.xz) that begins with an empty block, open it in Archives
expected: the image file, ready to extract
actual: an empty window: such a file looks like a tar without files to the archive library, and that is what was shown
evidence: tools/test_uitpakken.py "B237"
fixed in: 3a65da2

## B238 [medium] [fixed] Making a large 7z fills the memory of the computer
case: L5-archives   screen: Files, Compress to 7z   build: 0a48864f   browser: -
steps: select a folder with a few GB of videos, Compress, choose 7z
expected: the archive is made on the drive
actual: the whole compressed content is kept in /tmp first, and /tmp is memory: with 8 GB of memory the computer gets very slow or the job fails
evidence: tools/test_uitpakken.py "B238" (looks where the open files of the job are)
fixed in: 261c253

## B239 [low] [fixed] The second name of a file from a tar cannot be opened or extracted by itself
case: L5-archives   screen: Archives   build: 0a48864f   browser: -
steps: open a tar in which one file has two names (a hard link, as in many backups), open the second name or extract only that one
expected: the file
actual: an empty file, or a message that the archive is damaged
evidence: tools/test_uitpakken.py "B239"
fixed in: fbf25ec

## B240 [medium] [fixed] A photo or a launcher copied from an exFAT or NTFS drive stayed marked as a program, and such a launcher started without a question
case: Files, copy and move from another drive   screen: Files; the desktop   build: e3ac273   browser: BugOS image 44 (KIO 6.32), container, files with mode 0755 and a mount list that says exfat in place of an exFAT drive
steps: copy a folder from an exFAT USB drive to your home folder, or drop a launcher (.desktop) from it on the desktop, and double-click that launcher
expected: a photo is not a program, and KDE asks before it starts a launcher that it does not know
actual: every copied file was executable (0755), and the command in the launcher ran at once
evidence: tools/test_files.py
fixed in: c07a78e

## B241 [medium] [fixed] Apps that are installed only for you (the Store's direct apps) got no updates on a laptop that sleeps at night
case: bugos-update-doosjes.service, flatpak-user-update.service   screen: Updates   build: e3ac273   browser: BugOS image 44 (systemd 259 as PID 1 and as the user's manager, NetworkManager 1.56, flatpak 1.18), container
steps: install Claude or ChatGPT from the Store, let the laptop sleep every night, and open it in the morning
expected: the app is updated once the laptop is connected again
actual: both services ran before Wi-Fi was back; one skipped the day, the other failed to update and still ended well, and the next try was the next night
evidence: tools/test_os_system.sh, tools/test_package.sh
fixed in: 08a339d 395b2b0

## B242 [medium] [fixed] Go back failed while BugOS was updating itself
case: bugos-updates terug   screen: Updates, Go back   build: e3ac273   browser: BugOS image 44 (rpm-ostree 2026.3 and its daemon on a small system installed from a container image), container
steps: open a laptop in the morning, so that the automatic update starts, and press Go back in Settings, or run bugos-updates terug
expected: BugOS goes back to the previous version, or says in plain words that something else is busy
actual: nothing happened: a raw error of rpm-ostree in a terminal, and "try again in a few minutes" in Settings after the question and the password
evidence: tools/test_os_system.sh, tools/test_os_settings.py
fixed in: 63e785e

## B243 [medium] [fixed] Documents on a second drive was the home folder again after every restart
case: xdg-user-dirs.service, bugos-open-drives   screen: Files, Settings (Locations)   build: e3ac273   browser: BugOS image 44 (xdg-user-dirs 0.18, systemd 259 as the user's manager; the drive was made up), container
steps: put Documents on a second drive inside the computer (Settings, Locations), restart and sign in
expected: Documents is still the folder on that drive
actual: Documents was the home folder again, because the folders were checked before BugOS had opened the drive; the files seemed gone and new ones went to another place
evidence: tools/test_os_system.sh, tools/test_image.sh
fixed in: f971119

## B244 [medium] [fixed] An extra folder with the name of a file in the home folder stopped the transfer
case: WIN-12   screen: Get everything from your old PC   build: c0904e2   browser: Python 3.12, PySide6 6.12, offscreen
steps: use a stick with the extra folders "Notes" and "Work", have a file called "Notes" in the home folder, and transfer
expected: both folders come along, and the file stays
actual: the transfer stopped with "Is the drive still plugged in? Try again.", every time, and "Work" did not come along either
evidence: tools/test_switch_slimmer.py
fixed in: 37f7e33

## B245 [medium] [fixed] Files in the six folders with a name that was already there stayed on the stick without a word
case: WIN-13   screen: Get everything from your old PC, summary   build: c0904e2   browser: Python 3.12, PySide6 6.12, offscreen
steps: have a cv.txt of your own in Documents, and transfer from a stick that has another cv.txt in Documents
expected: both files are there, the second one with a second name; the same file does not come twice
actual: the cv.txt from the stick stayed there, and the summary said "Your files are in place."
evidence: tools/test_switch_slimmer.py
fixed in: f77dc8a

## B246 [low] [fixed] A drive that does not say whose it is shows "From ? on ?"
case: WIN-14   screen: Get everything from your old PC, choose the drive   build: c0904e2   browser: Python 3.12, PySide6 6.12, offscreen
steps: plug in a drive with a BugOS-Switch folder without bugos-switch.json (the copy on Windows was not finished)
expected: the card says what is known about the drive, like its free space
actual: the card said "From ? on ?"
evidence: tools/test_switch_stick.py
fixed in: b807407

## B247 [low] [fixed] In an English window, fonts that Windows could not copy are called "Lettertypen"
case: WIN-15   screen: Get everything from your old PC, summary; BugOS Switch on Windows, your files   build: c0904e2   browser: Python 3.12, PySide6 6.12, offscreen
steps: transfer from a stick on which Windows could not put one of your fonts, with BugOS in English
expected: the summary names the part in your own language: Fonts
actual: the summary said "a few files from Lettertypen"; the window on Windows showed the names from bugos-switch.json too, also "Documents" in Dutch
evidence: tools/test_switch_slimmer.py, tools/test_os_apps.py
fixed in: 793a368

## B248 [low] [fixed] After a transfer nothing in the window has the keyboard, and texts are a window of their own for an instant
case: WIN-16   screen: Get everything from your old PC; also rows in Settings, question dialogs, Store, Task Manager, print, password and title bar   build: c0904e2   browser: BugOS 2026.12.21 (KWin on Wayland, virtual screen, Qt 6.11)
steps: press Transfer with the keyboard and wait until it is done (or fails, or press Undo), then press Enter or Space
expected: the main button has the keyboard; a part of a window is never a window of its own
actual: nothing had the keyboard: the pressed button is switched off during the work and loses it for good; and a label shown before it had a place in the window was a complete window first (never on screen, about 3 ms each, 243 times when Settings opens)
evidence: tools/test_design_rules.py, tools/test_switch_slimmer.py
fixed in: f9479f4

## B249 [low] [fixed] A damaged log of an earlier transfer stops "Get everything from your old PC" from opening
case: WIN-17   screen: Get everything from your old PC; Undo   build: c0904e2   browser: Python 3.12, PySide6 6.12, offscreen
steps: damage one step in ~/.local/share/bugos/overstap/logboek.json (for example a number instead of an entry) and open the window
expected: the window opens, and Undo puts back what the other steps say
actual: the window did not open, a new transfer stopped at its end and Undo stopped halfway, because one step had no kind
evidence: tools/test_switch_slimmer.py
fixed in: ebaa281

## B250 [medium] [fixed] Removing a Windows program waits up to an hour for another Windows program that is open
case: WIN-18   screen: Settings, Apps; Store, Installed; Windows programs   build: c0904e2   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: remove a Windows program, open another Windows program while its uninstaller runs, then finish or cancel the uninstaller
expected: BugOS says at once that it is gone, or that it is still there
actual: it went on with "Removing" until every other Windows program was closed, at most an hour; a Windows service of the program itself kept it waiting too
evidence: tools/test_programmas.py
fixed in: dd4835e

## B251 [low] [fixed] A program that you open while Windows programs are being updated is stopped a minute later, and a first preparation can wait for ever
case: WIN-19   screen: Opening a Windows program (.exe) after a BugOS update with a new Wine; the very first Windows program   build: c0904e2   browser: BugOS 2026.12.21 (Wine 11, KWin on Wayland, virtual screen)
steps: after an update of Wine open a Windows program, and a second later another one; keep the second one open
expected: the second program waits for the update, starts and stays open; a preparation that hangs ends with a message
actual: the second program started in the session of the update and was stopped with it 60 seconds later, with whatever was open in it; and wineboot --init had no time limit, so with a Wine that hangs "Please wait" stayed for ever
evidence: tools/test_exe.sh
fixed in: f0178fc

## B252 [low] [fixed] A broken or empty .msi gets the advice to add a Microsoft component
case: WIN-20   screen: Opening a Windows installer (.msi) that is empty, a web page, or half a download   build: c0904e2   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: save an empty file, a web page or the first half of a download as setup.msi and open it
expected: one line that says what is wrong with the file: empty, a web page, not a Windows program, or incomplete
actual: the install started, failed, and BugOS said "A Microsoft component may be missing. Add it in Windows programs."
evidence: tools/test_exe.sh, tools/test_wine_install.py
fixed in: 328cf09

## B253 [low] [fixed] Uninstalling the last Windows program offers to remove the Windows folder too, and the folder stays
case: WIN-21   screen: Uninstall a program (from Start, the Store, Settings or Windows programs)   build: c0904e2   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: uninstall your only Windows program, tick "Also remove the Windows folder (C: drive)" and look for the folder; do it again right after you installed another program, and while a Windows program is open
expected: it is only offered when no other program is installed, and then the folder goes, or the window says why it stays
actual: it was also offered right after another program was installed; the folder stayed without a word when a Windows program was open, and it always stayed when the home folder is behind a link (/home is a link to /var/home)
evidence: tools/test_install_window.py
fixed in: e5fe6c2

## B254 [medium] [fixed] Uninstalling a Windows program takes the file types of all other Windows programs away
case: WIN-22   screen: Uninstall a program (from Start, the Store, Settings or Windows programs); Windows programs   build: c0904e2   browser: BugOS 2026.12.21 (Wine 11, Qt 6.11, offscreen)
steps: install two Windows programs that open their own files, uninstall one and open a file of the other from Files; also open Windows programs, install something with "Install a Windows program…" and look at the list
expected: only the file types of the program that you removed go; a program that you install from the window is in its list when it is done
actual: the file types of every other Windows program went too and Wine did not make them again, so their files no longer opened with a double-click; the new program was only in the list after you closed the window and opened it again
evidence: tools/test_wine_install.py, tools/test_programmas.py
fixed in: 95fe86e 9461fae d52be5f

## B255 [medium] [fixed] "Open in quarantine" is offered for apps that can never open there
case: L5-vm-quarantine   screen: Start, Files, Quarantine   build: 0a48864f   browser: BugOS 2026.12.21 in a virtual machine
steps: right-click a Windows program, a web app, an Android app or a Steam game in Start, choose Open in quarantine
expected: the choice is only there for apps that work in quarantine
actual: the choice was there for every app; the quarantine box closed again at once, without a word
evidence: tools/test_quarantaine.py, tools/test_start_data.py and tools/test_shell.py "B255"
fixed in: 1d0243d

## B256 [medium] [fixed] After an update, Start keeps what it knew about Windows programs, web apps and Android apps
case: L5-start-cache   screen: Start   build: 0a48864f   browser: -
steps: install an update that changes how Start reads the apps, restart, open Start
expected: Start reads the apps again with the new version
actual: Start remembers its list as long as the program that made it has the same date, and on a real BugOS computer every program has the same date (0) for ever
evidence: tools/test_start_data.py "B256"
fixed in: 559e645

## B257 [low] [fixed] Sleep on "Never" said that game mode paused it
case: DIS01   screen: Settings, Power   build: f2b92e0e   browser: BugOS source (Qt 6.12, offscreen)
steps: set Sleep to Never in Power, turn game mode on, and open Power again
expected: no line about game mode at Sleep, because there is nothing to pause
actual: the row said "Paused while Game mode is on."
evidence: tools/test_settings_dependencies.py, repro/DIS01.py
fixed in: 83e31e3

## B258 [medium] [fixed] "Fix scaling for apps" changed nothing and said "Done"
case: DIS02   screen: Settings, Display, Advanced scaling; Troubleshoot   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: set the screen to 150 %, switch "Fix scaling for apps" off or on, look at an X11 program, then open App scaling in Troubleshoot
expected: X11 programs become larger and softer, or sharp and small, and Troubleshoot says which of the two it is
actual: nothing changed (the setting went to a file that KWin does not read for this), the page said "Done", and Troubleshoot called blurry programs "Sharp" and repaired nothing
evidence: tools/test_app_scaling.py, tools/test_help.py, repro/DIS02.py
fixed in: 6037e74

## B259 [medium] [fixed] Only looking at the second screen made the text of Windows programs smaller
case: DIS03   screen: Settings, Display   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: use one screen at 150 % and one at 100 %, click the 100 % screen in Display, and start a Windows program
expected: looking at a screen changes nothing
actual: Windows programs got text for 100 % on a 150 % desktop, until you looked at the first screen again
evidence: tools/test_app_scaling.py, repro/DIS03.py
fixed in: 9a91878

## B260 [medium] [fixed] Windows programs had text that was too small until you opened Display in Settings
case: DIS04   screen: Windows programs   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: start a Windows program with a new account on a screen of 150 %, without opening Display first; or change the size outside Settings and start one
expected: the text has the size of the screen
actual: text for 100 %, a third too small, and a size that changed outside Settings was never followed
evidence: tools/test_app_scaling.py, tools/test_start_data.py, repro/DIS04.py
fixed in: 9a91878

## B261 [medium] [fixed] "Sound with a notification" did nothing
case: DIS05   screen: Settings, Notifications   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: switch "Sound with a notification" off and let a KDE app send a notification with a sound
expected: no sound
actual: the sound still played: the switch only wrote a note that no program reads
evidence: tools/test_os_settings.py, repro/DIS05.py
fixed in: eb7c22e

## B262 [medium] [fixed] Do not disturb held the message back, but its sound still played
case: DIS06   screen: Desktop, notifications   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: turn Do not disturb on (or fill the screen with a film while "Quiet during games and movies" is on) and let an app send a notification with a sound
expected: no message on the screen and no sound, and the sound is back afterwards
actual: no message on the screen, but its sound played as always
evidence: tools/test_shell_dbus.sh, repro/DIS06.py
fixed in: 4247034

## B263 [medium] [fixed] Charge limit said "Limit charging to 0%"
case: DIS07   screen: Settings, Power   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Power on a laptop that picks the limit itself (charge_types, such as Lenovo's conservation mode)
expected: a line that is true, without a made-up percentage
actual: the row promised to stop charging at 0 %
evidence: tools/test_power.py, repro/DIS07.sh
fixed in: e8d10dd

## B264 [medium] [fixed] A setting that could not be saved looked saved
case: DIS08   screen: Settings, Power, Display, Notifications and other pages   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill the disk or lock a settings file, and change Screen off, Sleep, Do not disturb or Night light
expected: "Couldn't save the setting.", and the page shows what is really set
actual: the new choice stayed marked, nothing was saved, and nothing said so
evidence: tools/test_os_settings.py, tools/test_native_account.py, repro/DIS08.py
fixed in: 9199328

## B265 [low] [fixed] The battery line said "on battery" with the charger in, and showed 104 %
case: DIS09   screen: Settings, Power; taskbar   build: f2b92e0e   browser: BugOS source (Qt 6.12, offscreen)
steps: open Power on a laptop whose battery reports "Unknown" with the charger in, or holds a little more than its own "full"
expected: "plugged in, not charging", and never more than 100 %
actual: "80% · on battery" while the row below it said that the times for the charger apply, and 104 % in Settings and in the taskbar
evidence: tools/test_os_settings.py, tools/test_start_data.py, repro/DIS09.py
fixed in: a6d9368

## B266 [low] [fixed] "Battery drained during sleep" while the battery had stayed at 100 %
case: DIS10   screen: Settings, Power; Troubleshoot   build: f2b92e0e   browser: BugOS source (Qt 6.12, offscreen)
steps: let a laptop on its charger sleep without reaching low power, and open Power and Troubleshoot
expected: "Sleep didn't reach low power."
actual: both said that the battery drained during sleep
evidence: tools/test_power.py, tools/test_help.py, repro/DIS10.py
fixed in: aa40373

## B267 [medium] [fixed] A value that is none of the buttons was shown as another one
case: DIS11   screen: Settings, Display, Power and Sign-in options   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: use a screen for which KWin picked 135 %, or set the lid to "Shut down" in KDE's own settings, and open Display and Power
expected: no button is marked, and the row says what it is now
actual: the nearest button was marked: 125 % for 135 %, "Sleep" for a lid that shuts the computer down, "Ask" for a power button that does nothing
evidence: tools/test_native_sound_display.py, tools/test_power.py, tools/test_native_account.py, repro/DIS11.py
fixed in: e30949b

## B268 [medium] [fixed] In game mode, closing the laptop did not make it sleep
case: DIS12   screen: Game mode; Settings, Power   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: turn game mode on (a game does that by itself) and close the laptop, or press a power button that is set to Sleep
expected: the laptop sleeps; game mode only stops the sleep that comes by itself
actual: the laptop stayed on, also in a bag, while Power went on saying "Sleep"
evidence: tools/test_game_mode.sh, repro/DIS12.py, repro/DIS12_logind.sh
fixed in: 32a79b5

## B269 [medium] [fixed] "Keep this display?" did not go back when a screen was unplugged meanwhile
case: DIS13   screen: Settings, Display   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: with two screens, choose another resolution, unplug one of them while "Keep this display?" is open, and click nothing
expected: what nobody kept goes back, on every screen as soon as it is there
actual: nothing went back, the safety timer failed in the same way, and the bad resolution came back with the screen, also after a restart
evidence: tools/test_native_sound_display.py, repro/DIS13.py, repro/DIS13_systemd.sh
fixed in: f144952

## B270 [low] [fixed] Power and Sign-in options did not say that Sleep or Keep awake decides
case: DIS14   screen: Settings, Power and Sign-in options   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set Screen off to Never and Sleep to 10 min, or turn Keep awake on in the quick menu, and open Power and Sign-in options
expected: one line at Screen off, Sleep and the lock that names what decides, with a link to it
actual: the rows showed their times as if they counted, while the screen went dark after 10 minutes, or the computer never slept and never locked
evidence: tools/test_settings_dependencies.py, repro/DIS14.py, repro/DIS14_systemd.sh
fixed in: 10f736e

## B271 [low] [fixed] HDR stayed on when Settings stopped during "Keep this display?"
case: DIS15   screen: Settings, Display   build: f2b92e0e   browser: BugOS source (Qt 6.12, offscreen)
steps: turn HDR on and let Settings stop while it asks "Keep this display?"
expected: HDR goes off by itself after a moment, as a new resolution does
actual: HDR stayed on, also on a screen that stays dark with it
evidence: tools/test_native_sound_display.py, tools/test_settings_gaming.py, repro/DIS15.py, repro/probe_hdr.py
fixed in: d865cb3

## B272 [medium] [fixed] Charge limit showed what was switched in BugOS, not what the battery did
case: DIS16   screen: Settings, Power   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set a limit of 60 % in Windows or in the BIOS and open Power, or turn the limit on and let a laptop sleep whose firmware forgets it
expected: the switch shows whether the battery really stops, and the limit is still there after a sleep
actual: the switch said off while the battery stopped at 60 %, and on while the battery charged on to 100 %
evidence: tools/test_power.py, tools/test_sleep_log.py, repro/DIS16.sh
fixed in: 045f0d7

## B273 [medium] [fixed] Now and then a click on Night light changed the switch and not the screen
case: DIS17   screen: Settings, Display; quick menu   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: click Night light on and off, some tens of times
expected: the screen follows every click
actual: between 1 in 3 and 1 in 32 clicks did nothing: the switch and the file said one thing, the screen did another; every other setting of KDE was saved in the same way
evidence: tools/test_os_settings.py, tools/test_start_data.py, tools/test_light_mode.sh, repro/DIS17.py
fixed in: bb9e565

## B274 [low] [fixed] HDR, SDR content brightness and Adaptive sync had no Beta label
case: DIS18   screen: Settings, Display   build: f2b92e0e   browser: BugOS source (Qt 6.12, offscreen)
steps: open Display with a screen that has HDR and a variable refresh rate
expected: a Beta label at the three rows, because they have not run on a real PC yet
actual: no label, while "HDR in games", which needs this switch, has one
evidence: tools/test_settings_gaming.py, repro/DIS18.py
fixed in: 45c3012

## B275 [low] [fixed] "Test notification" did nothing while Do not disturb was on
case: DIS19   screen: Settings, Notifications   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: turn Do not disturb on and click Test notification
expected: the row says that Do not disturb holds it back
actual: nothing came, and nothing said why
evidence: tools/test_settings_dependencies.py, repro/DIS19.py
fixed in: 58f6e27

## B276 [low] [fixed] Battery usage lost the whole Sunday on which summer time starts
case: DIS20   screen: Settings, Power, Battery usage   build: f2b92e0e   browser: BugOS source (Qt 6.12, offscreen)
steps: use a laptop on its battery on the last Sunday of March and just after midnight, and open Battery usage on Monday
expected: that Sunday counts in "Last 24 hours" and "Last 7 days"
actual: its file was deleted in the first hour of Monday, so both missed the whole day
evidence: tools/test_battery_usage.py, repro/DIS20.py
fixed in: 38e7582

## B277 [medium] [fixed] The status checks of the taskbar pile up on a slow computer
case: L5-vm-slow   screen: Taskbar, quick menu   build: 0a48864f   browser: BugOS 2026.12.21 in a virtual machine
steps: use BugOS on a slow or very busy computer and look in Task Manager
expected: at most one check of the internet, the sound and the battery at a time
actual: every 20 seconds a new check started, also when the last one had not answered yet: up to eight at once, which made the computer slower still
evidence: tools/test_shell.py "one read of the status at a time"
fixed in: 9c9de54

## B278 [medium] [fixed] Switching a startup app off took your own app out of Start, lost its command on a full disk, or did nothing
case: SET-01   screen: Settings, Startup apps   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: make ~/.config/autostart/mail.desktop a link to the app's own launcher (~/.local/share/applications/mail.desktop) and switch the app off in Startup apps
expected: the app does not start by itself, and is still in Start
actual: Hidden=true was written through the link into the launcher, so the app was gone from Start; a link to a system app could never be switched off; on a full disk the entry became empty; 'Hidden = true' stayed when you switched the app on
evidence: tools/test_settings_meer.py
fixed in: d5d33c4

## B279 [medium] [fixed] Startup apps showed an app as off that started at every sign-in
case: SET-02   screen: Settings, Startup apps   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: use a home folder in which GNOME's Startup Applications (Ubuntu) switched an app off (X-GNOME-Autostart-enabled=false), sign in, open Startup apps
expected: the page says that the app starts, as it does, and you can switch it off
actual: the app started at every sign-in while Settings said 'Does not start by itself'; Task Manager said on; an app that is off for the whole computer said 'on' after the switch and stayed off
evidence: tools/test_settings_meer.py
fixed in: 735669c

## B280 [medium] [fixed] An app you removed stayed in Startup apps as on, and could not be taken off the list
case: SET-03   screen: Settings, Startup apps; Task Manager, Startup   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: add an app from the Store in Startup apps, remove the app in the Store, open Startup apps
expected: the app is no longer in the list and does not start
actual: the row still said 'Starts when you log in', with only a switch; a removed website still opened at every sign-in
evidence: tools/test_settings_meer.py, tools/test_native_store.py, tools/test_task_manager.py
fixed in: 08ea8e2

## B281 [medium] [fixed] App permissions said that an app could not reach your files, while it could
case: SET-04   screen: Settings, Privacy and security, App permissions   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: give an app access to your home folder with Flatseal (or flatpak override --filesystem=home), or take it away for all apps, and open App permissions
expected: the page says on for each app that can reach your files, and off for one that asks but does not get it
actual: the page said off, or did not list the app, while it could read and change all your files; it said on for apps that got nothing, and 'All files' for an app that only sees the programs of BugOS
evidence: tools/test_app_permissions.py
fixed in: 5162525

## B282 [medium] [fixed] A switch in Settings that could not be changed went back without a word, or showed a choice that was not saved
case: SET-05   screen: Settings: Updates (Show the start-up menu), Personalisation (BugOS desktop), Gaming and coding, Taskbar; Apps, a Windows program, Advanced options   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: press a switch whose change fails (the script behind it ends with an error); or pick High DPI scaling for a Windows program on a full disk
expected: a short message that the setting was not saved, and the page shows what is saved
actual: the switch went back and nothing was said; the dialog of the Windows program kept showing the choice that was not saved
evidence: tools/test_os_settings.py, tools/test_app_scaling.py; Snap windows, Show snap suggestions and Double-click to open are part of B264
fixed in: 89c1306

## B283 [low] [fixed] A file that is not a picture became your background
case: SET-06   screen: Settings, Personalisation, Choose your own photo; Photos, Set as background   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose a web page that was saved as party.jpg, or a PNG that was not downloaded completely
expected: a message that the file cannot be used, and the photo that you had stays
actual: 'Your background has changed.', an empty desktop, and the copy of the photo from before was deleted
evidence: tools/test_os_settings.py, tools/test_settings.py
fixed in: 5ce02c0

## B284 [low] [fixed] Personalisation did not show which background you have, or marked the wrong one
case: SET-07   screen: Settings, Personalisation, Background   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: click Dot (dark), then choose your own photo; open the page again
expected: the picture that is in use is marked; none with your own photo
actual: Dot (dark) stayed marked with your own photo in use, and after opening the page again nothing was marked
evidence: tools/test_settings.py, tools/test_os_settings.py
fixed in: eae7803

## B285 [medium] [fixed] The system report still held names and addresses that it says it removed
case: SET-08   screen: Settings, Troubleshoot, Save report; bugos-help --report   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: with Bluetooth headphones as default device, a second person on the computer, and a wrong sudo password in the journal, save the report and read it
expected: no user name, MAC address or serial number in any file, as README.txt says
actual: the address of the headphones and the phone, the names of the other people, a user name of two letters and the name in run-media-jan-STICK.mount were still in it; /home/jansen became ~sen for the account jan
evidence: tools/test_report.py
fixed in: 590eb8a

## B286 [low] [fixed] Updates kept showing an old answer to 'Updates happen by themselves'
case: SET-09   screen: Settings, Updates   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the page, run bugos-updates hand in a terminal, go to another page and back
expected: the switch shows that updates do not come by themselves
actual: the switch stayed on for as long as Settings was open
evidence: tools/test_settings.py
fixed in: 5466b90

## B287 [medium] [fixed] Free up space deleted files from the Trash for good without saying so, and counted what it could not delete
case: SET-10   screen: Settings, Troubleshoot, Storage, Free up space (on a disk that is almost full)   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: have something in the Trash for more than 30 days, press Free up space
expected: a question that names the Trash before anything is deleted for good, and afterwards the size that was really freed
actual: the files were deleted for good and no text named the Trash; a folder that could not be deleted was counted as freed ('Freed 3.0 GB'); a drive open in a folder in the Trash would have been emptied with it
evidence: tools/test_help.py
fixed in: dc3a16a

## B288 [high] [fixed] On hotel or guest Wi-Fi the sign-in page opened in the Text editor, so you could not get online
case: SET-11   screen: Welcome, Internet; Settings, Troubleshoot, Internet; the notification of the network   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: on a new computer without a browser, connect to a network that wants you to sign in on a web page, press Open sign-in page (or Open browser in Troubleshoot, or Log in on the notification)
expected: the sign-in page of the network opens, you can fill it in, and you are online
actual: the page opened in the Text editor as code (or nothing opened); without internet you could not download a browser either
evidence: tools/test_network_sign_in.py (with --web in the image), tools/test_help.py, tools/test_os_apps.py, shell/test/meldingen_test.cpp
fixed in: e66428d

## B289 [medium] [fixed] Default apps offered the Text editor for web links and for Excel files
case: SET-12   screen: Settings, Default apps, Internet and Spreadsheets (Excel)   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: on a new BugOS without a browser open the menu of Internet and choose the only app in it
expected: only apps that can open web addresses (or Excel files) are offered
actual: the Text editor was offered and set, Settings said Done., and then every link in every app opened as code in a text window and every Excel file as rubbish
evidence: tools/test_programmas.py
fixed in: 4601379

## B290 [low] [fixed] About this computer: old free space, the logo for light in dark, and 31 GB for 32 GB of memory
case: SET-13   screen: Settings, About this computer   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the page, download a few games, open the page again; look in dark; look on a computer with 32 GB
expected: the free space of now, a logo that you can see, and 32 GB
actual: the free space of the first time (also in Copy details), a ladybug without a head, and 31 GB
evidence: tools/test_settings.py
fixed in: b221400

## B291 [medium] [fixed] Troubleshoot said nothing when a repair did not help
case: SET-14   screen: Settings, Troubleshoot, Problems   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: without a working sound server press Restart audio; or with Wi-Fi blocked by the switch on the laptop press Turn on
expected: a message that it did not work
actual: the button said Working…, the page looked again, and the same problem was back with the same button and no word
evidence: tools/test_help.py
fixed in: 4b61ce2 aa7106c

## B292 [medium] [fixed] Advanced listed KDE pages made for phones, and a Login Screen page that does nothing
case: SET-15   screen: Settings, Advanced; the search field of Settings   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Advanced, or search for energy, hotspot or login screen
expected: only pages that do something on this computer, as in KDE's own System Settings
actual: Energy, Wi-Fi, Wired Network, Hotspot and Cellular Network of Plasma Mobile were listed, and Login Screen for a login program that BugOS does not start
evidence: tools/test_settings_advanced.py
fixed in: 659ee6f

## B293 [low] [fixed] Troubleshoot said 'Results copied.' before there were any
case: SET-16   screen: Settings, Troubleshoot, System report, Copy results   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the page and press Copy results within the first seconds; paste
expected: the button works once there is something to copy
actual: 'Results copied.', and not one result on the clipboard
evidence: tools/test_help.py
fixed in: cc7744e

## B294 [low] [fixed] Enter did nothing in '... stopped working'
case: SET-17   screen: the window that comes when an app crashes   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: press Enter when the window comes up
expected: the app opens again: Reopen is drawn as the default button
actual: nothing happened; the focus was on Details
evidence: tools/test_crash.py
fixed in: 18b7ed9

## B295 [low] [fixed] The Game mode switch in Settings did not follow the quick menu or a game
case: SET-18   screen: Settings, Gaming and coding   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the page, turn Game mode on in the quick menu (or start a game), look at the switch; go to another window and back
expected: the switch is on
actual: the line under Performance overlay followed at once, the switch above it stayed off, also after coming back
evidence: tools/test_settings_dependencies.py
fixed in: dc74679

## B296 [low] [fixed] Settings asked questions, gave advice and explained how to click, and mixed 'log in', 'login name' and 'sign in'
case: SET-19   screen: every page of Settings; the first lines of Backup, Cloud backup, Android apps and Windows programs   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Updates, Startup apps, Default apps and Login and password, and read the line under the title and the rows
expected: short labels and one plain line, in the words of other systems (Sign-in options, Lock automatically, Scale)
actual: 'Did something go wrong? One button takes you back.', 'The fewer, the sooner your computer is ready.', 'Click ... to choose another program', 'Stepping away?', 'Log in without a password'
evidence: repro/SET19.py; tools/test_settings.py (the words), tools/test_settings_search.py (old names and links still work)
fixed in: 75e86f7 34f8247

## B297 [low] [fixed] Recently used in Start stayed empty because of a switch in Privacy, and its card did not say so
case: SET-20   screen: Settings, Taskbar and Start, Below Pinned   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: turn 'Remember the files you opened' off in Privacy, then choose Recently used
expected: a line on the card that names what keeps it empty, with a link
actual: 'Done.', and nothing ever appeared in Start
evidence: tools/test_settings_dependencies.py
fixed in: 7aa00f6

## B298 [low] [fixed] An error from Flatpak was shown as 'No apps yet'
case: SET-21   screen: Settings, My apps; Settings, Privacy and security, App permissions; the Store, My apps   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: damage a file in ~/.local/share/flatpak/repo (as a full disk or a power cut does) and open My apps
expected: a message that the list could not be read; what the page showed stays
actual: 'No apps yet' and 'No apps have asked for this yet.' while two apps were installed: the exit code of flatpak list was thrown away
evidence: tools/test_app_permissions.py, tools/test_app_options.py
fixed in: c663692

## B299 [medium] [fixed] Remember the files you opened and Clear recent files skipped BugOS's own apps
case: SET-22   screen: Settings, Privacy and security, Activity; Text editor, PDF reader, Videos   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: switch Remember the files you opened off, open a text file, a PDF and a video; press Clear at Clear recent files; open the three apps again
expected: the apps keep no names while it is off, and all lists are empty after Clear
actual: the names were still in Recent files, Recently opened and Continue watching, while Settings said that the list was empty
evidence: tools/test_settings_meer.py, tools/test_teksteditor.py, tools/test_pdf.py, tools/test_videos.py
fixed in: 34eeb49

## B300 [low] [fixed] Keyboard kept showing the old keys after you changed a shortcut
case: SET-23   screen: Settings, Keyboard, Shortcuts; also Captures, Gaming overlay and Contrast themes   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: change the keys of Files from Win+E to Win+J in Keyboard shortcuts and open Keyboard
expected: Win + J on both pages
actual: Win + E: the card was fixed text
evidence: tools/test_shortcuts.py; the real shortcut service of KDE in the image
fixed in: 2ef1509

## B301 [medium] [fixed] Home said that you never made a backup while your cloud backup ran today
case: SET-24   screen: Settings, Home, For you   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: sign in to Cloud backup and let it make a backup; open Settings
expected: All good: your files are backed up
actual: No backup this week. You have not made a backup yet., every time you open Settings
evidence: tools/test_settings.py
fixed in: 5cda4b3 0968044

## B302 [low] [fixed] Home in Settings said 'All good' while the disk was full
case: SET-25   screen: Settings, Home, For you   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill the disk with your files until less than 3 % is free and open Settings
expected: a row that says that the disk is almost full, with a button to Troubleshoot
actual: 'All good. Nothing needs your attention.' under a card that said '0 GB free'
evidence: tools/test_settings.py
fixed in: a68220c

## B303 [low] [fixed] The Save window got names with two endings wrong, and a report replaced an older one without a question
case: SET-26   screen: Settings, Troubleshoot, Save report; every Save window with .tar.zst or .tar.gz   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: press Save report, type 'printer problem' and save; do the same once more; choose ZIP archive
expected: 'printer problem.tar.zst', a question before the first one is replaced, and 'bugos-report-....zip'
actual: 'printer problem.zst.tar.zst', no question and the older report gone, and 'bugos-report-....tar.zip'
evidence: tools/test_kiezer.py, tools/test_report.py
fixed in: 1f642ad

## B304 [low] [fixed] With a contrast theme the taskbar kept the grey of light or dark, and 'Background of the bar' did not say what the theme does
case: SET-27   screen: the taskbar of the new desktop; Settings, Taskbar and Start, Background of the bar   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Settings, Contrast themes, Aquatic (Desert, Dusk, Night sky), Apply; then change Background of the bar
expected: the bar has the colour of the theme and is solid, and the card says that the contrast theme sets the colours
actual: a see-through grey or white with a blur; with Night sky the choice did nothing without a word. The line that explains it also cut off the text of its card when it came while the page was open
evidence: tools/test_shell.py, tools/test_settings_dependencies.py
fixed in: e810f29

## B305 [high] [fixed] A standard account saw the firewall as off while it was on, and was asked for an administrator's password
case: NET-01   screen: Settings, Firewall   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: sign in with a standard account, open Firewall, Privacy and security, or Mobile devices with Phone Link on
expected: the pages say that the firewall is on, and ask nothing
actual: a question for an administrator's password on each page (every 5 seconds on Mobile devices), and after it 'Off · other devices on the network can reach this computer'
evidence: repro/NET01.sh, tools/test_firewall.py, tools/test_settings_meer.py, tools/test_phone_link.py
fixed in: ffb165c

## B306 [medium] [fixed] With a hotspot on, Firewall said that everything is let in while it is blocked
case: NET-02   screen: Settings, Firewall   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: turn on the hotspot, open Firewall
expected: the apps and rules are shown as firewalld applies them to the hotspot
actual: every app was 'Allowed' and the hotspot's network let everything in, while firewalld blocked it
evidence: repro/NET02.sh, tools/test_firewall.py
fixed in: 174b608

## B307 [low] [fixed] Firewall said 'Blocked' for an app that other computers can reach
case: NET-03   screen: Settings, Firewall   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open a port in the zone 'drop' or 'block' of a network, or put the addresses of another computer in a zone that lets them in (firewall-cmd --add-source), open Firewall
expected: the app is not called blocked
actual: 'Blocked' while another computer could reach it
evidence: repro/NET03.sh, tools/test_firewall.py
fixed in: a4df6a1

## B308 [low] [fixed] Firewall showed NetworkManager's internal words (bridge, tun)
case: NET-04   screen: Settings, Firewall   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: use a VPN or a virtual machine, open Firewall
expected: the kind of network in plain words
actual: 'bridge' and 'tun' as the kind of network
evidence: repro/NET04.sh, tools/test_firewall.py
fixed in: d39bfce

## B309 [low] [fixed] Firewall, Details: 'No recent changes' that was not true, and raw log lines
case: NET-05   screen: Settings, Firewall, Details   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: remove a rule, open Details; do the same with a standard account
expected: short sentences about what changed; no Details without the right to read them
actual: raw journal lines, and 'No recent changes' for an account that may not read the journal
evidence: repro/NET05.sh, tools/test_firewall.py
fixed in: 618d416

## B310 [low] [fixed] No sound card: 'Dummy Output' was 'In use'
case: NET-06   screen: Settings, Sound   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open Sound on a computer without a sound card
expected: the page says that there are no speakers
actual: 'Dummy Output', In use, with a volume slider
evidence: repro/NET06.sh, tools/test_native_sound_display.py
fixed in: 1191821

## B311 [medium] [fixed] Sound missed a plugged-in headset, a new default output and the volume keys
case: NET-07   screen: Settings, Sound   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open Sound, plug in a headset, change the default output or press the volume keys
expected: the page shows it within a few seconds
actual: the page kept what it showed when it was opened
evidence: repro/NET07.sh, tools/test_native_sound_display.py
fixed in: 1facc1a

## B312 [low] [fixed] Sound server gone: 'No speakers found', 0 % and a slider that did nothing
case: NET-08   screen: Settings, Sound   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: stop the sound server, open Sound
expected: the page says that sound does not respond
actual: 'No speakers found' with a slider at 0 %
evidence: repro/NET08.sh, tools/test_native_sound_display.py
fixed in: dd7b5c0

## B313 [low] [fixed] Volume above 100 %: choosing 100 % did nothing, and the microphone showed the wrong number
case: NET-09   screen: Settings, Sound   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: set the volume above 100 % in another app, then choose 100 %
expected: the volume becomes 100 %, and each number is right
actual: nothing changed, and the microphone showed another number than its own
evidence: repro/NET09.sh, tools/test_native_sound_display.py
fixed in: d393b31

## B314 [low] [fixed] An app moved to another output by hand stayed there when another output was chosen
case: NET-10   screen: Settings, Sound   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: move an app to an output by hand, choose another output in Settings
expected: the app follows, or the page shows where it plays
actual: the app stayed on the old output, without a word
evidence: repro/NET10.sh, tools/test_native_sound_display.py
fixed in: 431ad40

## B315 [low] [fixed] A headset that did not answer was 'Connected'
case: NET-11   screen: Settings, Headset   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: turn the headset off while its receiver stays plugged in
expected: the page says that the headset is off or out of reach
actual: 'Connected', with settings that did nothing
evidence: repro/NET11.sh, tools/test_headset.py
fixed in: 86aeaa2

## B316 [low] [fixed] Headset page showed a refused choice, or an old value while the headset had the new one
case: NET-12   screen: Settings, Headset   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: choose a setting that the headset refuses
expected: the page shows what the headset has
actual: the refused choice stayed marked
evidence: repro/NET12.sh, tools/test_headset.py
fixed in: 3217516

## B317 [medium] [fixed] Bluetooth 'Forget' did nothing and said nothing while Bluetooth was off
case: NET-13   screen: Settings, Bluetooth   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: turn Bluetooth off, choose Forget at a device
expected: the device is forgotten, or the page says why not
actual: nothing happened, without a word
evidence: repro/NET13.sh, tools/test_native_network.py
fixed in: 9a1789c

## B318 [medium] [fixed] Two Bluetooth adapters: pairing used one, the rest of the page the other
case: NET-14   screen: Settings, Bluetooth   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: use a computer with two adapters (a built-in one and a stick), pair a device
expected: the page, its switch and pairing use the same adapter
actual: a paired device did not appear in the list, and the switch turned only one adapter off
evidence: repro/NET14.sh, tools/test_native_network.py
fixed in: a8eeb47

## B319 [medium] [fixed] Pair a new device: rows changed places under the mouse, and the keyboard lost its place
case: NET-15   screen: Settings, Bluetooth, Pair a new device   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: let the window search, move with Tab or the mouse to a device
expected: rows keep their place, new ones come at the end, the focus stays
actual: each new device or changed signal gave another order and rebuilt the list
evidence: repro/NET15.sh, tools/test_native_network.py
fixed in: 547c9f3

## B320 [medium] [fixed] The Bluetooth page did not follow the devices while it was open
case: NET-16   screen: Settings, Bluetooth   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open Bluetooth, turn a paired headset on or off
expected: its row shows Connected or Paired within a few seconds
actual: the row kept the state of when the page was opened
evidence: repro/NET16.sh, tools/test_native_network.py
fixed in: 9da45ea

## B321 [medium] [fixed] A right Wi-Fi password was thrown away when something else went wrong
case: NET-17   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: join a network whose router gives no address, with the right password
expected: the page says that it got no address, and the network stays saved
actual: 'Is the password right?', and the network with its password was forgotten
evidence: repro/NET17.sh, tools/test_native_network.py
fixed in: f0b189f

## B322 [low] [fixed] A known network that was saved under another name asked for its password again
case: NET-18   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: click a network whose saved name differs from the name of the network
expected: it connects with the saved password
actual: BugOS asked for the password and saved the network twice
evidence: repro/NET18.sh, tools/test_native_network.py
fixed in: 9a6a6b8

## B323 [high] [fixed] A standard account could not join a new Wi-Fi network
case: NET-19   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: sign in with a standard account, click a new network, type its password
expected: connected, and the network is saved for this account
actual: a question for an administrator's password; after Cancel the page asked whether the Wi-Fi password was right
evidence: repro/NET19.sh, tools/test_native_network.py
fixed in: 1355431

## B324 [medium] [fixed] Share window: two failures were not told, and Turn on lost the keyboard every 2 seconds
case: NET-20   screen: Share (Nearby sharing)   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: share a file that cannot be read or while turning on fails; move to Turn on with Tab
expected: the window says what went wrong; the focus stays on Turn on
actual: no message, and the button was made again every 2 seconds
evidence: repro/NET20.sh, tools/test_phone_link.py
fixed in: d2826b1

## B325 [medium] [fixed] The Wi-Fi page kept an old state after a lost connection, the quick menu or the airplane key
case: NET-21   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open the page, lose the connection or turn Wi-Fi off in the quick menu
expected: the page shows it within a few seconds
actual: it stayed 'Connected to Home' with the switch on
evidence: repro/NET21.sh, tools/test_native_network.py, tools/test_settings.py
fixed in: fb69a52

## B326 [medium] [fixed] Wi-Fi off with the laptop's own switch: the switch in Settings jumped back without a word
case: NET-22   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: turn Wi-Fi off with the switch or key of the laptop, turn it on in Settings
expected: the page says that the switch on the laptop keeps it off
actual: the switch jumped back, without a word
evidence: repro/NET22.sh, tools/test_native_network.py
fixed in: d1c8f40

## B327 [medium] [fixed] A hidden network failed at the first try, with the right name and password
case: NET-23   screen: Settings, Wi-Fi and internet, Other network   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: choose Other network, type the right name and password
expected: connected
actual: 'Are the name and password right?' after half a second; the second try worked
evidence: repro/NET23.sh, tools/test_native_network.py, tools/test_os_settings.py
fixed in: 859125a

## B328 [low] [fixed] A hidden network with a space at the end of its name could not be joined
case: NET-24   screen: Settings, Wi-Fi and internet, Other network   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: type a name that ends with a space
expected: BugOS looks for exactly that name
actual: the space was taken off, and the network was not found
evidence: repro/NET24.sh, tools/test_native_network.py
fixed in: 8aa2a03

## B329 [low] [fixed] Share window: the other person said no, and 'Confirm code' stayed for a minute
case: NET-25   screen: Share (Nearby sharing)   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: ask to pair, let the other device refuse
expected: the window says that the other device refused
actual: 'Confirm code' stayed on the screen for a minute
evidence: repro/NET25.sh, tools/test_phone_link.py
fixed in: 49cd98f

## B330 [high] [fixed] School or work Wi-Fi: after one typing error the right password was refused every time
case: NET-26   screen: Settings, Wi-Fi and internet, School or work network   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: make a typing error in the password, then type the right one
expected: connected with the password that was typed last
actual: the first password was sent again, and the window said that signing in did not work
evidence: repro/NET26.sh, tools/test_native_network.py
fixed in: 1e52c4f

## B331 [low] [fixed] A service that did not answer was shown as 'Off' or 'Nothing paired yet'
case: NET-27   screen: Settings, Wi-Fi and internet, Bluetooth   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: stop NetworkManager or the Bluetooth service, open the page
expected: the page says that it is not responding right now
actual: 'Off' with a switch, and 'Nothing paired yet'
evidence: repro/NET27.sh, tools/test_native_network.py, tools/test_settings.py
fixed in: 223c8c3

## B332 [low] [fixed] Bluetooth or Headset did not come while Settings was open when its hardware was plugged in
case: NET-28   screen: Settings   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open Settings, plug in a Bluetooth stick or a headset
expected: its page comes in the list
actual: the page came only after Settings was started again
evidence: repro/NET28.sh, tools/test_settings.py, tools/test_headset.py, tools/test_lighting.py
fixed in: 63fb25d

## B333 [low] [fixed] Sound, Wi-Fi and Bluetooth explained how to click
case: NET-29   screen: Settings, Sound, Wi-Fi and internet, Bluetooth   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: open these pages
expected: standard headings and one-line descriptions
actual: sentences such as 'Click a device to connect'
evidence: repro/NET29.sh, tools/test_native_sound_display.py
fixed in: 1c3c82f

## B334 [medium] [fixed] Home Wi-Fi with WPA3: the changed password was asked for, and then not used
case: NET-30   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: change the password of a WPA3 router, click the saved network, type the new password
expected: connected with the new password
actual: the old password was sent three times, and the page asked whether the new one was right
evidence: repro/NET30.sh, tools/test_native_network.py
fixed in: 9523039

## B335 [medium] [fixed] Changed Wi-Fi password: KDE's own window opened, and BugOS asked the same 40 seconds later
case: NET-31   screen: Settings, Wi-Fi and internet   build: 5ebd780c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: click a saved network whose password was changed
expected: BugOS asks for the new password, once
actual: KDE's password window opened after half a second, BugOS' own one after 40 seconds
evidence: repro/NET31.sh, tools/test_native_network.py
fixed in: 580020f

## B336 [high] [fixed] A desktop that crashes at every start left an empty screen, and the classic desktop never came
case: CPP01   screen: the desktop after signing in   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, a real systemd of the user)
steps: sign in while the BugOS desktop crashes at every start (a broken update, a damaged file)
expected: after a few tries the classic desktop comes, with a message that says why and how to go back
actual: systemd gave up at the fourth start, before the safety net counted enough of them: no taskbar, no Start and no classic desktop; a desktop that hung at the start was tried for ever
evidence: tools/test_os_system.sh
fixed in: 20bd039

## B337 [high] [fixed] The buttons of a notification under the bell did nothing
case: CPP02   screen: the notification centre   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, notify-send 0.8.9)
steps: close the card of "A new BugOS is available" with its cross (or have Do not disturb on), open the bell, press Update now
expected: the update starts
actual: the app was told that its notification was closed as soon as the card left the screen, so nobody listened: the notification went away and nothing else happened
evidence: shell/test/meldingen_test.cpp
fixed in: 1a8b7b6

## B338 [medium] [fixed] The volume, Wi-Fi and power messages were in Dutch on every English computer
case: CPP03   screen: the on-screen display, and the card "Notifications were paused"   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, English)
steps: set the language to English, press the mute key
expected: "Sound off"
actual: "Geluid uit"; the same for the microphone, Wi-Fi, Bluetooth, the touchpad, the power mode, and the card after a fullscreen game
evidence: shell/test/meldingen_test.cpp
fixed in: a358010

## B339 [medium] [fixed] One tray app that answered in a wrong form crashed the whole desktop, again at every start
case: CPP04   screen: the taskbar, tray icons   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: run an app whose tray icon has a tooltip, a picture or a menu in another form than agreed
expected: the taskbar leaves that part out
actual: the desktop crashed, started again, read the same answer and crashed again, until no desktop was left
evidence: shell/test/systeemvak_test.cpp
fixed in: 5db926e

## B340 [medium] [fixed] A notification that a program keeps up to date became a new one each time
case: CPP05   screen: the notification centre, and the number next to the clock   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, notify-send 0.8.9)
steps: install an app while a game is fullscreen, or close the card "Step 1 of 6" and wait for the next step
expected: one notification that says the latest step
actual: a row for every step under the bell, and after the game "6 notifications came in"
evidence: shell/test/meldingen_test.cpp
fixed in: 6f18762

## B341 [medium] [fixed] The text of a notification lost words after an "&", its apostrophes and its line breaks
case: CPP06   screen: a notification, and the notification centre   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, notify-send 0.8.9)
steps: run notify-send "Download complete" "Tom&Jerry.mkv", or send a text of two lines
expected: Tom&Jerry.mkv, and two lines
actual: "Tom", and both lines behind each other on one line; "Anna's" from an app that writes markup was "Annas"
evidence: shell/test/meldingen_test.cpp
fixed in: dde9e19

## B342 [medium] [fixed] The wallpaper is blurry on every screen above 100 %
case: CPP07   screen: desktop, lock screen, sign-in screen   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, real KWin, virtual screen)
steps: set Display, Scale to 125 % or more (or choose a picture that is wider than the screen) and look at the wallpaper
expected: the wallpaper is as sharp as the screen, and a photo of a phone stands upright
actual: it was read at the size in Qt's units and enlarged: at 200 % half the pixels; a photo that a phone took upright lay on its side
evidence: tools/test_shell.py, tools/test_lockscreen.py, tools/test_sddm_thema.py, shell/test/meldingen_test.cpp, review/cpp/repro/CPP07.sh
fixed in: e5f31b4

## B343 [medium] [fixed] The file window of an app opened partly outside the screen
case: CPP08   screen: the window behind Open and Save of an app from the Store   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, real KWin)
steps: put a small app window in a corner of the screen and choose Open or Save in it
expected: the file window is completely on the screen
actual: 290 px of it was outside the screen at the side, and 170 px at the top or 114 px at the bottom, with the title bar or the buttons
evidence: tools/test_kiezer.py, review/cpp/repro/CPP08.sh
fixed in: 68163c5

## B344 [medium] [fixed] Contrast themes had grey titles and window buttons, below the promised 7:1
case: CPP09   screen: the title bar of every window   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, KDecoration 6.8.4)
steps: turn on Dusk in Settings, Easier to see, Contrast themes, and look at the title of a window that is not active
expected: at least 7:1, as the theme promises
actual: 3.8:1 in Dusk (4.7:1 in Desert, 4.8:1 in Aquatic, 6.2:1 in Night sky); minimize, maximize and close down to 5.4:1
evidence: decoration/test/decoration_test.cpp, decoration/test/preview.cpp, tools/test_contrast_themes.py, review/cpp/repro/CPP09.sh
fixed in: 41ec482

## B345 [medium] [fixed] The card of a large screenshot showed a program icon instead of the picture
case: CPP10   screen: notifications   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: take a screenshot of a 4K screen with a photo on it (over 4 MB), or of three screens next to each other (over 8192 pixels wide)
expected: the card shows the screenshot
actual: the card shows a grey program icon
evidence: shell/test/meldingen_test.cpp, tools/test_shell.py, review/cpp/repro/CPP10.sh
fixed in: ce30eeb

## B346 [medium] [fixed] The tray showed a generic program icon although the app sent its own picture
case: CPP11   screen: the taskbar, tray   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: start a tray app that brings its own icons (an AppImage, a Flatpak, a program from a website)
expected: its own icon in the tray
actual: the grey program icon; two of those apps look the same
evidence: shell/test/systeemvak_test.cpp, review/cpp/repro/CPP11.sh
fixed in: ea436a2

## B347 [low] [fixed] A click in a tray menu reached another program when an icon left of it went away
case: CPP12   screen: the taskbar, menu of a tray icon   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open the menu of a tray app with the right mouse button, let the app on its left stop, click an item
expected: that app does what you clicked
actual: the click went to the app that now has that place in the row ("Pause" stopped the backup)
evidence: shell/test/systeemvak_test.cpp, tools/test_shell.py, review/cpp/repro/CPP12.sh
fixed in: 1f0f5d2

## B348 [low] [fixed] Five ordinary notifications pushed an urgent one off the screen
case: CPP13   screen: notifications   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, notify-send 0.8.9)
steps: get an urgent notification ("Battery almost empty"), then five chat messages
expected: the urgent card stays until you close it
actual: the sixth card pushed it away; it was only under the bell
evidence: shell/test/meldingen_test.cpp, review/cpp/repro/CPP13.sh (fixed together with B217)
fixed in: 7649853

## B349 [low] [fixed] A right click on the tray icon of an app that hangs stopped the whole desktop for three seconds
case: CPP14   screen: the taskbar, menu of a tray icon   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: right click the tray icon of a program that hangs, then use the taskbar or Start
expected: the desktop goes on; only that menu does not come
actual: the taskbar, Start, the clock and notifications stood still for 2.8 seconds
evidence: shell/test/systeemvak_test.cpp, tools/test_shell.py, review/cpp/repro/CPP14.sh
fixed in: 1f0f5d2

## B350 [low] [fixed] An app that was busy for more than 25 seconds lost its tray icon for good
case: CPP15   screen: the taskbar, tray   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: let a tray app change its icon and then be busy for half a minute (a large copy)
expected: its icon stays, and shows what the app says after that
actual: the icon disappeared and did not come back while the app went on running
evidence: shell/test/systeemvak_test.cpp (busy), tools/test_shell.py, review/cpp/repro/CPP15.sh
fixed in: cd2d853

## B351 [low] [fixed] Every open app counted as "just opened" after some switches in Settings
case: CPP16   screen: Start, Recently used   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, a real systemd user manager 255)
steps: open a few apps, then turn on Cloud backup in Settings (or lighting, instant replay, Developer mode)
expected: Recently used stays as it was
actual: every open app went to the top in another order, also after you emptied the list
evidence: shell/test/appstarts_test.cpp, review/cpp/repro/CPP16.sh
fixed in: c5f51d2

## B352 [low] [fixed] The window buttons were in the wrong place after a window became fixed or resizable
case: CPP17   screen: the title bar of every window   build: 7f76ce3d   browser: BugOS 2026.12.21 (KWin 6.8.4, KDecoration 6.8.4)
steps: open a window that fixes its size after it opened (many dialogs do), click the corner, click the button next to it
expected: the corner closes the window, the button next to it minimizes it
actual: the corner did nothing and the button next to it closed the window; the other way round, maximize could not be clicked
evidence: decoration/test/preview.cpp, review/cpp/repro/CPP17.sh
fixed in: 47d5031

## B353 [low] [fixed] After the classic desktop as a fallback, signing in again at once kept the classic desktop
case: CPP18   screen: signing in   build: 7f76ce3d   browser: BugOS 2026.12.21 (the real start scripts, stand-in desktops)
steps: get the classic desktop because the BugOS desktop crashed three times, sign out, sign in again within ten seconds
expected: BugOS tries its own desktop again, as the message says
actual: the classic desktop again; the password window did the same with the one of KDE
evidence: tools/test_os_system.sh, review/cpp/repro/CPP18.sh
fixed in: 8da9fcf

## B354 [low] [fixed] "You can find it under the bell" for a notification that was not there
case: CPP19   screen: notifications   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, notify-send 0.8.9)
steps: get a notification that is only for now (a music player: "Now playing") during a fullscreen game, then leave the game
expected: no card, because nothing is under the bell
actual: "1 notification came in. You can find it under the bell.", and nothing was there
evidence: shell/test/meldingen_test.cpp, review/cpp/repro/CPP19.sh (fixed together with B340)
fixed in: 6f18762

## B355 [low] [fixed] A link named *.desktop to a pipe on the desktop froze the whole shell
case: CPP20   screen: the desktop   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: put a link "Game.desktop" to a named pipe in the folder Desktop
expected: an icon without a name of its own; everything else works
actual: no taskbar, no Start and no notifications until the link was gone, also after signing in again
evidence: shell/test/instellingen_test.cpp, review/cpp/repro/CPP20.sh
fixed in: d0e9698

## B356 [low] [fixed] After the shell stood still, a controller moved through the overlay by itself, or its buttons did nothing
case: CPP21   screen: controller overlay   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, controllers as pipes, no real one)
steps: move a stick while the shell stands still, and let go of the D-pad or the Guide button in that time
expected: the overlay stands still, and A chooses
actual: the kernel threw the letting go away, so the overlay kept moving, and A counted as a part of a Guide shortcut
evidence: shell/test/gamepads_test.cpp
fixed in: 1fcca1c

## B357 [low] [fixed] A picture with a %20 in its file name was missing from its notification
case: CPP06   screen: a notification, a tray icon, Start   build: 4d599ab5   browser: BugOS 2026.12.21 (Qt 6.11, notify-send 0.8.9)
steps: run notify-send --hint=string:image-path:/tmp/50%20off.png Photo x, with a picture of that name
expected: the picture on the card
actual: no picture: the shell looked for "50 off.png"
evidence: tools/test_shell.py
fixed in: d44f6ce

## B358 [high] [fixed] On an RX 5600 or 5700, every Apply also overclocked the memory to its maximum
case: GAM-01   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: turn Advanced tuning on with an RX 5600 or 5700, lower only the power limit, press Apply
expected: only the power limit changes
actual: the memory clock was set from 875 to 950 MHz too, and Apply was on before anything was changed
evidence: tools/test_gpu_tuning.py
fixed in: 54a38ec

## B359 [medium] [fixed] Tuning kept after a crash reset was gone after the next restart, while Settings still showed it
case: GAM-02   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: let the computer crash with tuning on, start again, set a milder tuning, press Keep changes, restart
expected: the tuning that you kept is set again
actual: the card had its defaults, and the page showed the tuning as if it were in use
evidence: tools/test_gpu_tuning.py
fixed in: dba8eec

## B360 [medium] [fixed] Built-in AMD graphics said "Advanced tuning: On.", could not turn it off, or offered it for nothing
case: GAM-03   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: open Graphics card on a computer with only an AMD processor with graphics, open Advanced
expected: Advanced tuning says what the kernel does, and is not there when it unlocks nothing
actual: it said On while it was off, and after a click "after a restart" stayed for ever
evidence: tools/test_gpu_tuning.py
fixed in: ffdf59f

## B361 [medium] [fixed] A sleeping AMD card in a laptop lost its settings on the page, and Apply would throw the tuning away
case: GAM-04   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: keep a power limit for the second card of a laptop, let the card go to sleep, open Graphics card
expected: the page shows the values of the card
actual: power limit, fan and clocks were not there, and Apply was on and would save an empty set
evidence: tools/test_gpu_tuning.py
fixed in: 7c6f68c

## B362 [medium] [fixed] Graphics card showed the saved tuning while the card did not have it
case: GAM-05   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: keep a tuning, then put another card in the computer, or start with bugos.gpu=default, and open the page
expected: another card starts clean, and a tuning that is not in use is not shown as if it were
actual: the page showed the power limit and fan curve of the old card, or 250 W while the card ran at 304 W
evidence: tools/test_gpu_tuning.py
fixed in: 3ba0176

## B363 [low] [fixed] The line that the power limit holds the clock back went away after Apply
case: GAM-06   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: on an RX 6000 or 7000 card raise the GPU clock, lower the power limit, press Apply and Keep changes
expected: the row goes on saying that the card may not reach this clock
actual: the line was gone, although nothing had changed
evidence: tools/test_gpu_tuning.py, tools/test_settings_dependencies.py
fixed in: 538ea66

## B364 [low] [fixed] Turning Advanced tuning off removed your own amdgpu.ppfeaturemask
case: GAM-07   screen: Settings, Graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for rpm-ostree
steps: start with a kernel argument amdgpu.ppfeaturemask of your own, turn Advanced tuning on and off again
expected: your own argument is back
actual: it was gone
evidence: tools/test_gpu_tuning.py
fixed in: d4bc8b8

## B365 [low] [fixed] The crash guard reset nothing when BugOS's own list of tuning was missing or damaged
case: GAM-08   screen: start-up, crash guard of the graphics card   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /sys
steps: let the computer hang on its tuning while state.json is missing, empty or cut off, and start again
expected: the card starts with its own values
actual: the guard thought that nothing was tuned, and LACT set the same tuning again
evidence: tools/test_gpu_tuning.py
fixed in: de34cc8

## B366 [low] [fixed] Lighting turned off while the password was asked started all the same, with the switch off
case: GAM-09   screen: Settings, Lighting   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for systemctl and pkexec
steps: turn Lighting on, turn it off again while the password window is open, then close that window
expected: Lighting is off
actual: the lighting server ran, now and at every sign-in, and the memory buses could stay open
evidence: tools/test_lighting.py
fixed in: 2e6f953

## B367 [low] [fixed] Lighting said nothing when a setting could not be saved, and "Couldn't start" when turning off failed
case: GAM-10   screen: Settings, Lighting   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), settings folder that cannot be written
steps: make the settings folder unwritable and choose an effect or turn Lighting off
expected: a short message, and the switch says how it is
actual: the click looked fine but was not saved; a service that could not be stopped gave "Couldn't start"
evidence: tools/test_lighting.py
fixed in: 38a0b02

## B368 [medium] [fixed] A cloud backup or app update went on downloading in game mode, while Settings said that it waits
case: GAM-11   screen: Game mode; Settings, Gaming, Waiting now   build: ec6c95c   browser: BugOS image 44, container with systemd 259
steps: start a game while the cloud backup or an app update is busy
expected: the download stops, and goes on after the game
actual: systemd refused to freeze it, the download went on, and Settings showed it under Waiting now
evidence: tools/test_game_mode.sh
fixed in: 1947b6a

## B369 [low] [fixed] HDR for one game stayed on for good when the screen was off as the game ended
case: GAM-12   screen: Game profiles, HDR for one game   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for kscreen-doctor
steps: turn HDR on for one game, play it, switch the television off, end the game, switch it on again
expected: HDR goes back to off
actual: HDR stayed on, and nothing put it back later
evidence: tools/test_game_profiles.py
fixed in: 1e974e1

## B370 [medium] [fixed] "1 game, added when Steam closes" was not true
case: GAM-13   screen: Settings, Console mode, Add my other games to Steam   build: ec6c95c   browser: BugOS image 44, container with systemd 259
steps: turn on Add my other games to Steam while Steam runs, then close Steam
expected: the games are in Steam the next time it opens
actual: nothing happened until the next sign-in
evidence: tools/test_steam_shortcuts.py
fixed in: 8e542a3

## B371 [medium] [fixed] The test view swapped X and Y of Xbox controllers
case: GAM-14   screen: Settings, Controllers, test view   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), codes of the kernel's drivers
steps: open the test view with an Xbox controller and press X
expected: X lights up
actual: Y lit up, and X for Y
evidence: tools/test_controllers.py
fixed in: 83b978a

## B372 [medium] [fixed] An Xbox controller over Bluetooth had half pressed triggers and a dead right stick in the test view
case: GAM-15   screen: Settings, Controllers, test view   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), codes of the kernel's drivers
steps: connect an Xbox controller over Bluetooth and open the test view
expected: nothing moves until you touch it, and stick and triggers do what you do
actual: both triggers stood at 50%, moved with the right stick, and the real triggers did nothing
evidence: tools/test_controllers.py
fixed in: dfe1f7b

## B373 [low] [fixed] A Switch Pro controller showed a made-up "battery 55%"
case: GAM-16   screen: Settings, Controllers   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for UPower
steps: connect a controller that only reports a battery level, and open Controllers
expected: no percentage
actual: the 55% that UPower says must be ignored
evidence: tools/test_controllers.py
fixed in: bc2e44d

## B374 [medium] [fixed] A clip or recording that could not be written was called saved, shown as running, or not mentioned
case: GAM-17   screen: Captures, Win+Alt+G and Win+Alt+R   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: fill the disk, or unplug the drive of the captures folder, and save a clip or start a recording
expected: a short message that it did not work
actual: "Clip saved" for a file of 0 bytes, a recording icon without a recording, or nothing at all
evidence: tools/test_captures.py
fixed in: 2c80aa1

## B375 [medium] [fixed] Unplugging the charger, the end of game mode or a changed setting ended the recording that you started
case: GAM-18   screen: Captures, Win+Alt+R   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: with Record what happened on, start a recording with Win+Alt+R, then unplug the charger
expected: the recording goes on until you stop it
actual: it stopped, with the normal message that it was saved
evidence: tools/test_captures.py
fixed in: 91b8b1e

## B376 [medium] [fixed] When the recorder died during a recording nothing was said, and three times turned Record what happened off
case: GAM-19   screen: Captures, Win+Alt+R   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: let gpu-screen-recorder crash during a recording
expected: a message that the recording stopped
actual: only the icon went away; after three times Record what happened stayed off
evidence: tools/test_captures.py
fixed in: 6862968

## B377 [medium] [fixed] "Change..." during a recording was refused, but had already thrown the screen permission away
case: GAM-20   screen: Settings, Captures, Screen, Change   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: start a recording, choose Change... under Screen, stop the recording, start a game
expected: a refused click changes nothing
actual: the permission was gone and Record what happened did not start in the next game
evidence: tools/test_captures.py
fixed in: 0cf103e

## B378 [low] [fixed] Screenshot in the controller overlay saved all monitors in one picture
case: GAM-21   screen: Controller overlay, Screenshot   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for Spectacle
steps: with two monitors, take a screenshot from the overlay
expected: a picture of the monitor with the game
actual: both monitors were in it
evidence: tools/test_captures.py
fixed in: 9613dfb

## B379 [low] [fixed] "Clip saved: Last 10 minutes" for a clip of two seconds
case: GAM-22   screen: Captures, Win+Alt+G   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: press Win+Alt+G right after a game starts; change the captures folder during a recording
expected: the message fits what was saved, and tells of every recording that was saved
actual: it named the length from Settings, and a recording in the old folder gave no message
evidence: tools/test_captures.py
fixed in: 0639af1

## B380 [low] [fixed] Captures did not say that nothing is recorded on the battery, nor that the replay goes to the disk
case: GAM-23   screen: Settings, Captures   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen)
steps: open Captures on battery power; choose Memory with a replay that does not fit in the memory
expected: one line on the row for each
actual: the switch was on and Memory was chosen, without a word
evidence: tools/test_settings_dependencies.py, tools/test_captures.py
fixed in: cb47f1f

## B381 [low] [fixed] One wrong value in captures.json or lighting.json, and the page did not open
case: GAM-24   screen: Settings, Captures and Lighting   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen)
steps: put a list or infinity as a value in the file and open the page
expected: the page opens with the default for that value
actual: a Python error, also at sign-in for the lighting
evidence: tools/test_captures.py, tools/test_lighting.py
fixed in: 4e2f88f

## B382 [medium] [fixed] Recent games showed "legendary", "gogdl" or "sleep" as the name of a game, and kept it
case: GAM-25   screen: Settings, Gaming, Recent games   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen)
steps: play a game from Heroic, or one that BugOS added to Steam, and open Gaming
expected: the title of the game
actual: the name of a helper program, for good; one game could have two rows, and all Windows games that BugOS starts itself had one row together
evidence: tools/test_game_profiles.py
fixed in: a272188

## B383 [medium] [fixed] Stop in Steam did not stop a game that BugOS had added to Steam
case: GAM-26   screen: Steam from Flathub, a game that BugOS added   build: ec6c95c   browser: BugOS image 44, container, stand-in for Steam
steps: with Steam from Flathub, start such a game from Steam and press Stop
expected: the game ends
actual: the game went on, and the next start could count as ended at once
evidence: tools/test_steam_shortcuts.py
fixed in: 8136b7e

## B384 [low] [fixed] After five short visits, Console mode did not start any more, for no account
case: GAM-27   screen: Console mode   build: ec6c95c   browser: BugOS image 44, container, stand-in for gamescope and Steam
steps: go to Console mode and back to the desktop within a minute, five times, and go once more
expected: Console mode starts
actual: it went straight back with a message that something failed, also for other accounts
evidence: tools/test_console_mode.sh
fixed in: 5ca8481

## B385 [high] [fixed] Your lighting was not set at sign-in, and Settings showed no devices after turning Lighting on
case: GAM-28   screen: Lighting, at sign-in and in Settings   build: ec6c95c   browser: BugOS image 44, container with OpenRGB 1.0~rc2 and a virtual strip
steps: turn Lighting on and choose a colour, sign out and in
expected: the devices get your colour
actual: BugOS asked before OpenRGB had found the devices, set nothing and called it a success
evidence: tools/test_lighting.py
fixed in: cd14bd5

## B386 [low] [fixed] "Couldn't start Lighting." with the switch off, but the server was started again and again
case: GAM-29   screen: Settings, Lighting   build: ec6c95c   browser: BugOS image 44, container with systemd 259, stand-in for OpenRGB
steps: turn Lighting on with an OpenRGB that crashes at its start
expected: Lighting is off again, completely
actual: the server was tried every 10 seconds and at every sign-in, and the memory buses stayed open
evidence: tools/test_lighting.py
fixed in: 2b201c5

## B387 [medium] [fixed] A recorder that could not start was started again without a pause, about 20 times a second
case: GAM-30   screen: Captures, Record what happened   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: turn on Record what happened on a computer that cannot record, and start a game
expected: a few tries, then a message
actual: 170 starts in ten seconds, 50 lines a second in the journal, and nobody was told
evidence: tools/test_captures.py
fixed in: 7ed6e1e

## B388 [medium] [fixed] "Ready for anti-cheat?" advised Secure Boot on a computer whose Nvidia driver then no longer started
case: GAM-31   screen: Settings, Gaming, Ready for anti-cheat?   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), made-up /proc and /sys
steps: install BugOS for Nvidia with Secure Boot off, open the page and follow the advice
expected: the page first has the driver's key added
actual: it only said to turn on Secure Boot, and the driver no longer started
evidence: tools/test_settings_gaming.py, tools/test_drivers.py
fixed in: e26e700

## B389 [low] [fixed] "Ready for anti-cheat?" explained in paragraphs of two to four lines
case: GAM-32   screen: Settings, Gaming, Ready for anti-cheat?   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen)
steps: open Ready for anti-cheat?
expected: one short line on each row
actual: up to four lines, with words such as lockdown=none and SVM
evidence: tools/test_settings_gaming.py
fixed in: ebe785b

## B390 [low] [fixed] Captures, the game watcher and the portal wrote warnings about old GLib calls at every start
case: GAM-33   screen: journal   build: ec6c95c   browser: BugOS image 44 (GLib 2.88), container
steps: sign in and look in the journal
expected: no warnings
actual: a deprecation warning of GLib for each of these programs
evidence: tools/test_captures.py, tools/test_game_profiles.py, tools/test_print.py
fixed in: 5bf56a7

## B391 [medium] [fixed] A file with a very long name could be opened but not saved
case: found in the fix round   screen: Text editor, Photos (save, save as, rotate, crop), Print to a file, PDF viewer, Archives, Settings (Report a problem, wallpaper), Music, Task Manager   build: 9913fbf   browser: BugOS source (Qt 6.12, offscreen)
steps: give a text file or a photo a name of 234 to 255 bytes (80 Japanese letters are enough), change it and save, or rotate the photo
expected: the file is saved
actual: "File name too long": the hidden file that is written first got the whole name plus 22 bytes; a second name such as "name (2)" was too long as well
evidence: tools/test_teksteditor.py, test_fotos.py, test_print.py, test_report.py, test_muziek.py, test_task_manager.py, test_pdf.py, test_kiezer.py, test_uitpakken.py and test_os_settings.py "B391"
fixed in: ef7cafd

## B392 [low] [fixed] A file of one byte was "1 bytes"
case: found in the fix round   screen: Files, desktop, the Save window, Disks, messages about drives   build: 9913fbf   browser: BugOS source (Qt 6.12, offscreen)
steps: make a file with one character in it and choose Properties in Files
expected: 1 byte
actual: 1 bytes
evidence: tools/test_os_apps.py and tools/test_native_tools.py "B392"
fixed in: bab8501

## B393 [low] [fixed] The & in a name was missing in menus, on buttons and in tabs
case: UIL17   screen: Files (Move to, Copy to, Open with), Text editor and PDF viewer (recent files, tabs), Music, Videos, Settings   build: f2b92e0   browser: BugOS source (Qt 6.12, offscreen)
steps: make a folder called "R&D" in your home folder and open Move to in Files, or open "R&D.txt" and look at Recent files in the Text editor
expected: R&D
actual: "RD": Qt took the & for the mark of an Alt key; Alt+D also jumped to that tab, and a screen reader said "RD.txt"
evidence: tools/test_files.py, test_teksteditor.py, test_muziek.py, test_pdf.py, test_videos.py, test_native_printers.py, test_native_layout.py, test_shortcuts.py, test_windows_vm.py, test_kiezer.py, test_os_settings.py and test_titlebar.py "B393"
fixed in: e0e27c8

## B394 [low] [fixed] Failures in the first part of the shell's D-Bus test were not counted
case: tools/test_shell_dbus.sh   screen: the automatic check of every build   build: 9913fbf   browser: BugOS source (Qt 6.12, offscreen)
steps: run "bash tools/test_shell_dbus.sh" with a bugos-shell that comes without its D-Bus services
expected: the test fails (exit code 1)
actual: it printed FOUT 29 times and ended with exit code 0, so the build would have been green
evidence: tools/test_edges.py "B394"
fixed in: eea5c11

## B395 [low] [fixed] Another name for a file with a direction character in its name wrote a replacement mark in the name
case: follows from B128   screen: Files and desktop, Rename; Archives, Compress   build: 9913fbf   browser: BugOS source (Qt 6.12, offscreen)
steps: rename a file with a Hebrew or Arabic name that has such an invisible character in it, and change only a digit; or compress that file
expected: the new name has the same invisible character in the same place
actual: the character was gone and the name on the drive had the mark U+FFFD that Rename shows in its place
evidence: tools/test_files.py and tools/test_uitpakken.py "B395"
fixed in: b8b9187

## B396 [high] [fixed] The desktop keeps drawing without a pause while nothing happens
case: L5-vm-idle   screen: Taskbar, Start, quick menu   build: 0a48864f   browser: BugOS 2026.12.21 in a virtual machine
steps: sign in, do nothing, look at the processor time of bugos-shell and kwin_wayland (or run WAYLAND_DEBUG=1)
expected: a desktop where nothing moves draws nothing
actual: the scroll bar of the closed Start menu ran an endless animation; Qt drives every animation of a program with one clock, so every window of the desktop was drawn again at every tick (7 to 8 times in 15 s per window in the slow virtual machine, 60 times a second on a real one). bugos-shell took 160% and KWin 129% of a processor core; now 8% and 0%, and no window is drawn in 30 s
evidence: tools/test_shell.py "rest: nothing keeps moving" (four moments, also before Start was opened for the first time)
fixed in: 966aa3b fc00f56

## B397 [medium] [fixed] White knobs and icons on the light accent colour of three contrast themes
case: UIL11   screen: every app (switches, main buttons, Close), Welcome, Files, Snipping Tool, Videos, Music, Terminal   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose the contrast theme Aquatic, Dusk or Night sky, open Settings and look at a switch that is on; move the mouse over Close
expected: a clear knob on the switch and a clear cross on the button
actual: white on a light colour, 1.4:1 to 2.2:1; in the light theme the icon on a main button that is off was white on light grey too
evidence: tools/test_contrast_themes.py, tools/test_knip.py, tools/test_videos.py, tools/test_muziek.py, tools/test_terminal.py, tools/test_design_rules.py
fixed in: 4aed121

## B398 [high] [fixed] Pointer speed below the middle could not be set
case: UIL01   screen: Settings, Mouse and touchpad; Switch from Windows   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Settings, Mouse and touchpad, and drag Pointer speed to the left of the middle
expected: the pointer gets slower
actual: "That did not work." and the slider jumped back; busctl took the minus sign of the value for an option
evidence: tools/test_mouse_devices.py
fixed in: 5a34e59

## B399 [medium] [fixed] Over a video the title, Back and the window buttons are invisible in three contrast themes
case: UIL02   screen: Videos (the player)   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose the contrast theme Aquatic, Dusk or Night sky and play a video
expected: the name of the film, Back, minimize, maximize and close in white on the dark strip
actual: dark on dark (1.0:1 to 1.5:1); in Desert the time line did not show how far you are
evidence: tools/test_contrast_themes.py, tools/test_videos.py
fixed in: b31a56b

## B400 [medium] [fixed] With the keyboard you often cannot see where you are
case: UIL03   screen: every app, most of all Settings (Appearance, Taskbar, Contrast themes, Start)   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Settings > Taskbar and press Tab a number of times; do the same on Appearance, in Music, Characters and the text editor, and in a contrast theme
expected: a clear ring in the accent colour around the control you are on, every time
actual: no ring on a switch that is on, a chosen card or picture, the sidebar, most lists, the tabs, flat buttons and the lines about other settings; pages were stops of their own with nothing to see; in a contrast theme no button showed it
evidence: tools/test_accessible_names.py, tools/test_native_layout.py, tools/test_settings_dependencies.py
fixed in: e829abd a76eb8c

## B401 [medium] [fixed] Some new shortcuts were saved in a form that never works
case: UIL04   screen: Settings, Keyboard, Keyboard shortcuts, Change shortcut   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8)
steps: give Maximize window the keys Windows key + Shift + 1 (or Alt + PrtSc, or Windows key + 1 on the numeric keypad), save, press them
expected: the window is maximized
actual: nothing happened; the page showed the new shortcut as set and the old one was gone
evidence: tools/test_shortcuts.py
fixed in: decb992

## B402 [medium] [fixed] With only a keyboard a new shortcut could be recorded but never saved
case: UIL05   screen: Settings, Keyboard, Keyboard shortcuts, Change shortcut   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Change shortcut with the keyboard, press Ctrl + Alt + J, then Enter
expected: the new shortcut is saved, and Esc cancels
actual: Enter was recorded as the new shortcut, the same for Tab and Space; Save could only be clicked with a mouse
evidence: tools/test_shortcuts.py
fixed in: d1c3f3e

## B403 [medium] [fixed] A single letter could become a shortcut, and could then not be typed in any program
case: UIL06   screen: Settings, Keyboard, Keyboard shortcuts, Change shortcut   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8)
steps: click the keys of a shortcut, press only E, press Save, then type "hello" in any program
expected: the window does not accept a letter without Ctrl, Alt or Win
actual: it was saved; typing "hello" gave "hllo" and every e started the shortcut
evidence: tools/test_shortcuts.py
fixed in: 8d01a45

## B404 [medium] [fixed] Settings gave away Windows key + P without a question, and did not show whose key it was
case: UIL07   screen: Settings, Keyboard, Keyboard shortcuts   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, Plasma 6.8)
steps: give a shortcut, for example Minimize window, the keys Windows key + P or Windows key + Alt + S
expected: Settings asks "already in use" first, and lists the display, the touchpad and the screen reader with their keys
actual: no question, the page showed the new keys, and pressing them still switched the display; the three parts were not listed
evidence: tools/test_shortcuts.py
fixed in: 30953b6

## B405 [medium] [fixed] The screen reader never said a toast or a banner
case: UIL08   screen: every BugOS app, for example Settings   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, Orca 50)
steps: turn the screen reader on, and press a button in Settings of which the action fails
expected: the screen reader says "That did not work."
actual: it said nothing, for toasts and banners in all apps and for a wrong password in the password window
evidence: tools/test_accessibility.py, tools/test_videos.py
fixed in: 73eedb0

## B406 [medium] [fixed] The screen reader said another row than the one you are on, as soon as a row above it is hidden
case: UIL09   screen: Settings (sidebar, a list with a search field), Task Manager, Videos, Quarantine   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8)
steps: turn the screen reader on, open Settings > Sound and press Down a few times; or open Time zone, type "l", go to the list and press Down
expected: each time the name of the row you are on
actual: the name of another row, for example Athens while Berlin was chosen; the same in Task Manager (advanced view), in Videos after a search and in the app list of Quarantine
evidence: tools/test_accessibility.py, tools/test_videos.py, tools/test_quarantaine.py, tools/test_task_manager.py
fixed in: ded4eb2

## B407 [medium] [fixed] An empty check box or radio button cannot be seen in dark, true black and the contrast themes
case: UIL10   screen: Files (a file that exists already), Print, Disks, Cloud backup, every app with a check box   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose the dark theme or a contrast theme, open Print and look at "On both sides of the paper"
expected: an empty box in front of the words
actual: only the words: the box was as dark as the window (1.0:1 to 1.2:1); a box that was on had only a tick, and one that you cannot change looked the same as the others
evidence: tools/test_contrast_themes.py
fixed in: e25f120

## B408 [low] [fixed] A question window cuts off the end of a long file name, and nothing shows that something is missing
case: UIL12   screen: every question window, message and banner with a file name in it   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: in Photos, Files or a file window, choose a file with a name of about 100 characters without spaces and move it to the bin, replace it or open its properties
expected: the whole name, so that you see whether it ends in .pdf or .exe
actual: the name stops at the edge of the window (it needs 665 to 871 pixels and gets 512); a message or a banner makes its window as wide as the name
evidence: tools/test_native_layout.py
fixed in: 46a1ccf

## B409 [low] [fixed] The tool for translators misses the names of the Settings pages, and throws translations of them away
case: UIL13   screen: none (tools/collect-translations.py; seen in the sidebar of Settings in German)   build: f2b92e0e   browser: BugOS 2026.12.21 (Python 3.14)
steps: python3 tools/collect-translations.py de, translate everything, add by hand the page names that stay English, and run it again
expected: every text that an app asks for is in the list, and what is translated stays, as docs/TRANSLATING.md says
actual: 24 of 50 names in the sidebar stay English and their translations are deleted by the next run; a bash text with \" in it is listed with the backslash and never found; --help makes a file --help.json
evidence: tools/test_edges.py
fixed in: 289a0e1

## B410 [low] [fixed] In lists every row has a button with the same name, and a screen reader is not told of which row
case: UIL14   screen: Settings (Default apps, Users, Bluetooth, Printers, Privacy, Controllers, Time and language)   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Settings > Default apps with the screen reader on and go through the page with Tab
expected: every button says what it does and for which row
actual: eleven times "More, button, More"; the same for "Test" of two controllers and "Clear" of two lists
evidence: tools/test_accessible_names.py, tools/test_accessibility.py
fixed in: 1780637

## B411 [low] [fixed] A plus too many while you hold the first keys of a new shortcut
case: UIL15   screen: Settings > Devices > Keyboard > Keyboard shortcuts, "Change shortcut"   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: press the keys of a shortcut, hold Ctrl and then Shift
expected: "Ctrl+Shift+…"
actual: "Ctrl+Shift++…", and "Meta++…" for the Windows key alone
evidence: tools/test_shortcuts.py
fixed in: 7937ab5

## B412 [low] [fixed] While "Change shortcut" is open no shortcut works in any window, and they stay dead when Settings ends then
case: UIL16   screen: Settings > Devices > Keyboard > Keyboard shortcuts, "Change shortcut"   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8 in the image)
steps: 1. click the keys of a shortcut 2. click another window and press Win+Page Down 3. end Settings while the window is open and press it again
expected: the shortcut works in the other window, and also after Settings is gone
actual: nothing happens in both cases; after the second one all shortcuts are off until you sign in again
evidence: tools/test_shortcuts.py
fixed in: e02f2f0

## B413 [low] [fixed] Settings > Contrast themes does not follow its own shortcut
case: UIL18   screen: Settings > Accessibility > Contrast themes   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8 in the image)
steps: 1. use Aquatic 2. open Contrast themes 3. press Alt+Shift+PrtSc, the shortcut that the page names
expected: the page marks None, and Aquatic can be applied again
actual: the theme goes off, the page still marks Aquatic, and Apply stays greyed out when you click it
evidence: tools/test_settings_follow.py
fixed in: 357732c

## B414 [low] [fixed] One typing mistake in a translation, and a page of Settings does not open
case: UIL19   screen: Settings > Personalisation > Appearance, in a language with a dictionary   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. put a German dictionary in place with "{Link}" where the text has "{link}" 2. start Settings in German 3. click Appearance
expected: the page opens, with that one text in English
actual: nothing happens; only the journal has "KeyError: 'Link'"
evidence: tools/test_edges.py
fixed in: 13ab700

## B415 [low] [fixed] With "Animation effects" off every switch still slides
case: UIL20   screen: Settings > Accessibility > Animation effects; every switch in every BugOS app; the messages on a video   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. turn "Animation effects" off 2. click any switch
expected: the switch is on or off at once
actual: it slides for 170 ms; a message on a video fades for 260 ms; Settings itself still fades its pages until you start it again
evidence: tools/test_accessibility.py, tools/test_videos.py
fixed in: 370dfe7

## B416 [medium] [fixed] The on-screen keyboard in Settings does nothing: every change says "That did not work."
case: UIL21   screen: Settings > Accessibility > On-screen keyboard   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4, headless)
steps: turn On-screen keyboard on and click in a text field; turn it off and tap in a text field with a finger
expected: on, the keyboard comes; off, it does not
actual: both times "That did not work."; with a mouse it never came, and turned off it still came after a touch
evidence: tools/test_accessibility.py
fixed in: 8b4b985

## B417 [high] [fixed] Colour filters, inverted colours and the flash for alerts were never shown
case: UIL23   screen: Settings, Accessibility   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8)
steps: open Settings, Accessibility on any BugOS computer, or search for "Invert colours"
expected: the rows Colour filter, Invert colours and Flash the screen for alerts, because KWin has these effects
actual: the rows were hidden, and the search said that they are not available on this computer
evidence: tools/test_accessibility.py, tools/test_image.sh
fixed in: e2a3e63

## B418 [medium] [fixed] "Invert" did nothing and gave no sign of it
case: UIL24   screen: Settings, Accessibility, Colour filters   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8)
steps: press Invert, or Windows key + Ctrl + I, on a new account
expected: the colours of the screen are inverted, or Settings says that it did not work
actual: nothing happened: KWin leaves this effect off, Settings did not turn it on, and the shortcut it pressed did not exist
evidence: tools/test_accessibility.py, tools/test_kwin_bugos.py
fixed in: acb3942

## B419 [low] [fixed] The settings of a touchpad that is off can be changed, do nothing, and the page does not say so
case: UIL25   screen: Settings > Devices > Mouse and touchpad, on a laptop   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. turn "Touchpad on" off 2. change Pointer speed, Tap to click, Natural scrolling or Left-handed of the touchpad
expected: the rows cannot be used, and one line says that the touchpad is off, with a link
actual: every row can still be changed; nothing happens and nothing says why
evidence: tools/test_settings_dependencies.py
fixed in: d7d4ef2

## B420 [low] [fixed] Every small menu in Settings stays in memory after it closes
case: UIL26   screen: every "…" button in Settings; also the right-click menus of Files and the other apps   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. open and close the menu of a "…" button (or right-click a file in Files) many times 2. look at the memory of the program
expected: a menu that is closed takes no memory
actual: every menu that was ever opened stays: about 39 kB each in Settings and 31 kB in Files, until the window closes
evidence: tools/test_edges.py, tools/test_files.py
fixed in: 40ba4be

## B421 [medium] [fixed] Settings > Taskbar and Start: the buttons of a card are cut in half when a line appears in it
case: UIL27   screen: Settings > Taskbar and Start   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open the page with the style Dock and All apps below Pinned; choose the style Fixed and Recently used
expected: the cards that get a line become taller, and their buttons stay whole
actual: the cards stayed 114 px high and needed 137 px: their buttons showed 13 of 28 px until the window got another size
evidence: tools/test_settings_dependencies.py
fixed in: e810f29

## B422 [low] [fixed] After a change of theme some icons, links and two small windows keep the old colours
case: UIL28   screen: Settings (Power, lines about other settings), Print, App stopped, Music and the empty views of the apps   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Settings > Power, change the theme from light to dark while the window is open; do the same with the Print window and with "App stopped"
expected: everything takes the colours of the new theme
actual: the icons of the power modes stayed black on black, links stayed light turquoise on white, and Print and "App stopped" kept a light background with light words on it
evidence: tools/test_contrast_themes.py, tools/test_design_rules.py
fixed in: 2fd14c0

## B423 [low] [fixed] On a computer with two processor threads a page stays empty while other pages are busy, and the search then says that a setting "isn't available on this computer"
case: UIL30   screen: Settings, any page after Updates and Wi-Fi; the search   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, real KWin 6.8, two processor threads)
steps: 1. open Updates while it looks for updates 2. open Wi-Fi while it looks for networks 3. search for Resolution and click it
expected: the page Display with Resolution at once
actual: the page stays empty for 11 s; after 1 s Settings says "Resolution isn't available on this computer."
evidence: tools/test_settings.py, tools/test_settings_search.py
fixed in: 434d4a1

## B424 [low] [fixed] A dialog or page that goes away at the moment its background work is ready can take the whole program down
case: UIL32   screen: every page and dialog of Settings and the Store; also the Print window and a tab of the PDF reader   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. open a dialog that asks something in the background 2. close it at the moment that the answer is ready (within half a millisecond)
expected: the dialog closes and nothing else happens
actual: now and then the whole program crashes (signal 11): about 1 in 3000 dialogs closed at that moment; and an error in that work was not in the journal
evidence: tools/test_settings.py, tools/test_edges.py
fixed in: eba64c0

## B425 [medium] [fixed] Windows key + Ctrl + Enter did not start the screen reader
case: UIL33   screen: any screen, after signing in   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, Plasma 6.8)
steps: press Windows key + Ctrl + Enter, the keys that Settings > Accessibility and Settings > Keyboard name
expected: the screen reader starts, and stops when you press them again
actual: nothing happened: BugOS added the keys to an action that does not exist in Plasma 6.8, and tried it again at every sign-in
evidence: tools/test_sneltoetsen.py, tools/test_accessibility.py, tools/test_image.sh
fixed in: 71bc19b

## B426 [medium] [fixed] On a full disk Accessibility does not say that a setting was not saved, and "Big letters" says "Done."
case: UIL29   screen: Settings > Accessibility   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen, a really full disk)
steps: fill the disk, then turn on Sticky keys and Big letters
expected: a message that it did not work, and the switch shows what is really set
actual: both switches showed on, Sticky keys said nothing and Big letters said "Done.", while nothing was saved
evidence: tools/test_os_settings.py
fixed in: 9199328

## B427 [low] [fixed] Three settings that another setting switches off did not say so
case: UIL (remarks)   screen: Settings > Captures, Gaming and coding, Taskbar   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen, and the image with a real sound server)
steps: turn on "Microphone off" in Sound and record the microphone in Captures; run a game in gamescope with HDR in games; turn on Light mode on the classic desktop and choose Glass for the taskbar
expected: the row that does nothing says in one line which setting takes precedence, with a link to it
actual: no line on any of the three: the recording was silent for the microphone, HDR in games did nothing for the game in gamescope, and Glass was as solid as Solid
evidence: tools/test_settings_dependencies.py
fixed in: b8b075b

## B428 [medium] [fixed] Without a browser every web link opened as code in the Text editor
case: SET-28   screen: every link in an app or a message, for example Settings, About   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: on a new BugOS without a browser open a web link, or run xdg-open https://example.org
expected: a question to get a browser; and a browser that was just installed opens the link
actual: the Text editor opened with the HTML code of the page
evidence: tools/test_open_link.py, tools/test_os_system.sh, tools/test_image.sh
fixed in: d474d9d 152fbce

## B429 [critical] [fixed] With a full disk, closing the Text editor threw the unsaved text away without a question
case: EDI-01   screen: Text editor, closing the window and File > Exit   build: f971119   browser: BugOS source (Qt 6.12, offscreen)
steps: type in an untitled tab, let the disk get full, type more, close the window or choose File > Exit
expected: a bar says that the text cannot be kept and why, and closing asks to save it
actual: the window closed without a question or a message, and the new text was gone
evidence: tools/test_teksteditor.py
fixed in: a67f14c

## B430 [critical] [fixed] One open file with a name that is not valid UTF-8, and the unsaved text of every tab was lost at closing
case: EDI-02   screen: Text editor, session   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a file with a Latin-1 name (caf\xe9.txt from an old zip), type in a new tab, close the window, open the Text editor again
expected: both tabs come back, with the text you did not save
actual: the session was never written while that file was open; closing did not ask and the text was gone
evidence: tools/test_teksteditor.py
fixed in: 8ca9525

## B431 [critical] [fixed] A second start with a message or a large file became a second Text editor on the same session, and typed text was lost
case: EDI-03   screen: Text editor, opening a file while it is open   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: type a note, double-click a photo that is called holiday.txt, close the message, type more, close the window, open the Text editor again
expected: the second start hands its file over and stops, and everything you typed comes back
actual: after two seconds a second editor ran on the same session, and what was typed in the first one was gone
evidence: tools/test_teksteditor.py, tools/test_os_apps.py
fixed in: 022faf9

## B432 [high] [fixed] Save and Save all wrote over what another program had changed in the file, without a question
case: EDI-04   screen: Text editor, Save and Save all   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: change a file in a tab, let another program change the same file, go to another tab, choose File > Save all
expected: a question per changed file: Overwrite, Save as or Cancel
actual: the text of the other program was overwritten; of two changed files only the first one was noticed
evidence: tools/test_teksteditor.py
fixed in: 518717c

## B433 [high] [fixed] Pasted text could run a command at once in the Terminal
case: EDI-05   screen: Terminal, Paste   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: copy a text with an end mark hidden inside another end mark (ESC[20 ESC[201~ 1~) and a second line with a command, paste it in the Terminal; or paste one line with its line end in sh
expected: the text waits at the prompt until you press Enter
actual: the second line ran at once; in a shell without bracketed paste, one line with a line end ran at once, and lines that end with CR alone were pasted without the question
evidence: tools/test_terminal.py
fixed in: 216508f 2d39d13

## B434 [high] [fixed] A page printed from the Text editor in the dark theme was nearly empty: near white letters on white paper
case: EDI-06   screen: Text editor, Print   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose the Dark or Black theme, type some text in the Text editor, print it or save it as a PDF
expected: black letters on the paper
actual: near white letters (242 of 255) on white paper
evidence: tools/test_print.py
fixed in: 1f4c933

## B435 [high] [fixed] The Calculator gave a wrong answer when you went on with a negative number
case: EDI-07   screen: Calculator   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 3 - 8 =, then x²; or 5, ±, then x²; the same with the keys |x|, √, ^, cos and n!
expected: 25 for x²; an error for √ and n!
actual: -25 for x²; |x| gave -5, √ gave -2.236 and n! gave -120: the keys worked on 5 and put the minus back afterwards
evidence: tools/test_rekenmachine.py
fixed in: 57d5358

## B436 [medium] [fixed] With more than 20,000 matches, Replace all stopped half-way and said it was done, and Find previous went to the wrong place
case: EDI-08   screen: Text editor, Find and Replace   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a log with 25,000 times the word 'error', choose Replace all; or go to the end and choose Find previous
expected: every match is replaced; Find previous goes to the last match
actual: 20,000 were replaced and 5,000 not, with the message that it was done; Find previous went to line 20,000
evidence: tools/test_teksteditor.py
fixed in: 449285b

## B437 [medium] [fixed] Replace in folder skipped every file after the first 5,000 and said that it was done
case: EDI-09   screen: Text editor, Replace in folder   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a folder with 5,100 files, replace a word that is in file 5,050
expected: every file is done
actual: the files after the first 5,000 kept the old word, and nothing said so; the window stood still while it worked
evidence: tools/test_teksteditor.py
fixed in: 8c895a9 e1114f5

## B438 [medium] [fixed] Replace in folder changed a file twice when the folder also had a link to it
case: EDI-10   screen: Text editor, Replace in folder   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: make a folder with page-1.txt ('10 euro') and a symbolic link to it, replace 10 by 100 in the folder
expected: 100 euro
actual: 1000 euro, in a file without undo; the question said 2 files
evidence: tools/test_teksteditor.py
fixed in: 900b7f4

## B439 [medium] [fixed] Del, Ctrl+D and F5 in the list of files or the compare view changed the open text
case: EDI-11   screen: Text editor, list of files and compare view   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a folder, choose a file in the list on the left, press Del
expected: the open text stays as it is
actual: a letter went out of the open text (Ctrl+D doubled a line, F5 put the date in it)
evidence: tools/test_teksteditor.py
fixed in: 5274731

## B440 [medium] [fixed] While comparing, a file you opened stayed hidden, and Ctrl+W left a compare view that did nothing
case: EDI-12   screen: Text editor, compare view   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: compare two files, then double-click a third one in Files; or press Ctrl+W
expected: the third file is on screen; Ctrl+W closes the comparison
actual: the title named the third file and the comparison stayed on screen; after Ctrl+W it stayed too and no longer worked
evidence: tools/test_teksteditor.py
fixed in: b2be3c2

## B441 [medium] [fixed] A file name typed in a terminal gave an empty sheet when the Text editor was already open
case: EDI-13   screen: Text editor, second start (also PDF, Photos, Music, Videos, Android)   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: with the Text editor open: cd project; bugos-teksteditor notes.txt
expected: project/notes.txt opens in a new tab
actual: an empty tab with the name notes.txt, for a file in the folder of the open window; saving made a second file there
evidence: tools/test_os_apps.py
fixed in: 4df3139

## B442 [medium] [fixed] Save as put .txt behind a name that already had an ending
case: EDI-14   screen: Text editor, Save as   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open notes.md, File > Save as, choose another folder, press Save
expected: notes.md
actual: notes.md.txt (script.py.txt, Makefile.txt); choosing All files took the ending off the name
evidence: tools/test_teksteditor.py, tools/test_kiezer.py
fixed in: 2c69a92

## B443 [medium] [fixed] The characters U+2028 and U+2029 in a file became ordinary line breaks when you saved it
case: EDI-15   screen: Text editor   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a JSON file with U+2028 in a text, type a space at the end, save
expected: only the space is new
actual: the character became a line break in the middle of the text, and the file was no longer valid JSON
evidence: tools/test_teksteditor.py
fixed in: cd0372b

## B444 [medium] [fixed] One damaged byte in a UTF-8 file made every special character look wrong, and 'Save as UTF-8' then damaged them all
case: EDI-16   screen: Text editor   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a UTF-8 file with one odd byte (or cut off in the middle of a character), type a character, save
expected: the text reads as it should, and only what you typed is new in the file
actual: 'ZoÃ«' instead of 'Zoë' without a message; 'Save as UTF-8' then coded every special character twice
evidence: tools/test_teksteditor.py
fixed in: 330f6c7

## B445 [medium] [fixed] Find with Pattern on: an ordinary-looking pattern could freeze the window for good
case: EDI-17   screen: Text editor, Find with .* on   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: with three lines of words open: Ctrl+F, turn on .*, type (\w+\s?)+;
expected: an answer, or a message that it takes too long
actual: the window stood still for ever and had to be killed
evidence: tools/test_teksteditor.py
fixed in: aadcf89

## B446 [medium] [fixed] Comparing tables of some thousands of lines froze the window, and again after every change
case: EDI-18   screen: Text editor, Compare with   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a table of 5,000 lines, Compare with an older version of it (50 lines differ), then take one change over
expected: the comparison is there at once, and an arrow works at once
actual: the window stood still for 10 seconds, and 5 seconds more after each change; with 20,000 lines for minutes
evidence: tools/test_teksteditor.py
fixed in: e6cfd35

## B447 [low] [fixed] A JSON file of 1 MB on one line: every letter took more than a second
case: EDI-19   screen: Text editor   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Open a .json file of 1 MB that is one long line, and type in it
expected: as quick as the same text in a .txt file
actual: 1.3 s per letter against 0.45 s for plain text, and 4.4 s to open
evidence: tools/test_code.py
fixed in: 2c6659f

## B448 [medium] [fixed] Saving a file in a shared folder took it away from the others
case: EDI-20   screen: Text editor, Save   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: two accounts in one group: open the file of the other one in the shared folder, change it, save; or save a file with extra rights for one person
expected: the owner, the group and the rights stay as they were
actual: the file got the owner and the private group of the one who saved it, and the access list was gone, so the others could no longer change it
evidence: tools/test_teksteditor.py; repro/EDI20.sh with two accounts
fixed in: c74aa0b

## B449 [medium] [fixed] Dropping a file with control characters in its name on the Terminal ran a command
case: EDI-21   screen: Terminal, drag and drop   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: make a file with Ctrl+C, a command and a line end in its name, drag it from Files to the Terminal
expected: the name as text at the prompt
actual: the command in the name ran at once, without Enter
evidence: tools/test_terminal.py
fixed in: 90561d9

## B450 [medium] [fixed] The Terminal closed without a question while the program it was started with was still running
case: EDI-22   screen: Terminal, started with a program   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open an installer script from Files (it runs in the Terminal) and close the window while it is busy
expected: the question that something is still running, as for a typed command
actual: the window closed at once and the installer stopped half-way
evidence: tools/test_terminal.py
fixed in: 33284ac

## B451 [medium] [fixed] A web address that did not fit on one row opened cut off, and Find missed text that runs over the edge
case: EDI-23   screen: Terminal   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: let a program print a sign-in address that is longer than the window is wide, and Ctrl+click it on the first and the second row; Find a word that stands over the edge
expected: the whole address opens, from both rows; Find finds the word
actual: only the part on the first row opened, the second row was no link, and Find said that there was nothing
evidence: tools/test_terminal.py
fixed in: 35050ba

## B452 [medium] [fixed] 'exit' while a program still ran in the background left a dead tab
case: EDI-24   screen: Terminal   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: type 'sleep 600 &' and then 'exit'
expected: the tab closes
actual: the tab stayed; what you typed appeared, and nothing answered
evidence: tools/test_terminal.py
fixed in: b501a7c

## B453 [medium] [fixed] After Split side by side no key went to the other pane
case: EDI-25   screen: Terminal   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Ctrl+Shift+D; try to go back to the first terminal with the keyboard
expected: Alt+Left and Alt+Right go to the terminal on that side, as in Windows Terminal; the keys are in the menu
actual: there was no key for it, only the mouse; also Ctrl+Shift+C did nothing after a choice under Settings in the menu
evidence: tools/test_terminal.py
fixed in: 90a0d08

## B454 [medium] [fixed] The Calculator went on with the rounded answer: 1 ÷ 3 = × 3 = gave 0.9999999999999999
case: EDI-26   screen: Calculator   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1 ÷ 3 = × 3 =; the same with the memory: 1 ÷ 3 = Ctrl+M, then Ctrl+R × 3 =
expected: 1
actual: 0.9999999999999999
evidence: tools/test_rekenmachine.py
fixed in: 3c03dc1 66fdad3

## B455 [medium] [fixed] Paste in the Calculator could make another number of what you copied
case: EDI-27   screen: Calculator   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: copy 12,50 (English region), 0.125 (Dutch region), or two cells of a table below each other, and paste
expected: 12.50 and 0,125; two cells are not one number, so nothing is pasted
actual: 1,250, 125 and 12 × 13 = 156, without a word
evidence: tools/test_rekenmachine.py
fixed in: 436c998

## B456 [medium] [fixed] In English no flag was found by the name of its country, and the German flag was called Flag: DE
case: EDI-28   screen: Special characters   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: with BugOS in English: open Special characters, search for germany; click the German flag
expected: the German flag, with the name Flag: Germany
actual: nothing found, and the name was Flag: DE
evidence: tools/test_tekens.py
fixed in: 156eb91

## B457 [low] [fixed] "Replaced 3 times" turned into a red "Not found" after a quarter of a second
case: EDI-29   screen: Text editor, Find and replace   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Type "one cat two cat three cat", Ctrl+H, find cat, replace with dog, Replace all
expected: "Replaced 3 times" stays there until you search or type again
actual: a quarter of a second later it says "Not found" in red
evidence: tools/test_teksteditor.py
fixed in: dfa5816

## B458 [low] [fixed] No-break spaces: copy and Replace in folder changed them, Find could not find them, and Compare showed a difference between equal files
case: EDI-30   screen: Text editor   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Open a file with a no-break space (a French price: 10 000 €); copy it, search for the no-break space, Replace in folder with the file open, or compare it with an exact copy
expected: The no-break space is copied, found and kept, and equal files have no differences
actual: The copy and Replace in folder made an ordinary space of it, Find said "Not found", and Compare said "1 difference" that did not go away
evidence: tools/test_teksteditor.py
fixed in: ef66d28

## B459 [medium] [fixed] A disk that gets full while saving could damage the file; saving failed where rights cannot be changed
case: EDI-31   screen: Text editor, Save   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: in a shared folder where you cannot make files: save a longer text while the disk is nearly full; and save on a drive that refuses to change the rights of a file
expected: the old text is still in the file when saving fails; and saving works on a drive like that
actual: the file held a piece of the new text and had lost the old one; and on a drive like that every save failed
evidence: tools/test_teksteditor.py; repro/B459.sh with a disk that is really full
fixed in: 2b7dfd1

## B460 [low] [fixed] Reload did nothing and said nothing when the file could no longer be read
case: EDI-32   screen: Text editor, the bar for a file that another program changed   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Open a file and type in it; let another program save it as something else than text; press Reload
expected: A message that says why it cannot be loaded
actual: Nothing happened; a tab without changes kept showing the old text without a word
evidence: tools/test_teksteditor.py
fixed in: f9dde3b

## B461 [low] [fixed] Without permission to read a file: the message was about saving, and a file in a closed folder opened as an empty sheet
case: EDI-33   screen: Text editor   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Open a private file of somebody else, and a file in a folder that you may not enter
expected: "You don't have permission to open this file.", and no sheet
actual: "You may not change this file. Save it with 'Save as' ..." for the first, and an empty sheet with the name of the file for the second
evidence: tools/test_teksteditor.py
fixed in: 660953c 38429b3

## B462 [low] [fixed] Ctrl+], Ctrl+[ and Shift+Tab put the cursor at the end of the line
case: EDI-34   screen: Text editor, a code file   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Put the cursor after "hello" in "hello world", press Ctrl+] and type X
expected: "    helloX world"
actual: "    hello worldX"
evidence: tools/test_code.py
fixed in: 1d85ecb

## B463 [low] [fixed] Text typed without a pause of a second was not kept for a crash or a power cut
case: EDI-35   screen: Text editor, unsaved text   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Type on for 15 seconds without a pause of a whole second, and look at what is kept on the disk
expected: Nearly all of it is kept
actual: Nothing was kept until you paused for a second
evidence: tools/test_teksteditor.py
fixed in: cfeab49 0d3ca8d

## B464 [low] [fixed] Rename tab said "Leave empty", but then Save could not be pressed
case: EDI-36   screen: Terminal, menu of a tab > Rename   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Rename a tab, choose Rename again, empty the field
expected: Save works, and the tab is called after its folder or program again
actual: Save is off; the tab keeps the name you once gave
evidence: tools/test_terminal.py
fixed in: 6e5536d

## B465 [low] [fixed] Nine bytes of output froze the Terminal for seconds
case: EDI-37   screen: Terminal   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: printf '\033[999999I'
expected: The cursor goes to the last column at once
actual: The window stands still for about 5 seconds, and for 35 seconds with 80 such bytes
evidence: tools/test_terminal.py
fixed in: e997a0a

## B466 [low] [fixed] M+ and M− did nothing with a very small number
case: EDI-38   screen: Calculator, memory   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 0.0000001, MS, 5, M+, MR
expected: 5.0000001
actual: 0.0000001; the memory did not change and nothing said why
evidence: tools/test_rekenmachine.py
fixed in: 1f99280

## B467 [low] [fixed] After a very large answer every key of the Calculator took seconds
case: EDI-39   screen: Calculator   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 500! = ÷ 2 =
expected: every key works at once
actual: the window stood still for 3 to 10 seconds per key
evidence: tools/test_rekenmachine.py
fixed in: 07d1941

## B468 [medium] [fixed] Calculator strip, character grid and compare arrows: not for the keyboard, or silent for a screen reader
case: EDI-40   screen: Calculator, Special characters, Text editor   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Calculator: 12 + 3 =, then Tab to the strip; Special characters: turn the screen reader on and use the arrow keys; Text editor: menu > Compare with another file, take a change over without a mouse
expected: each part can be used with the keyboard, and a screen reader says where you are
actual: the strip and the arrows could not get the keyboard and no menu did the same; the grid had nothing for a screen reader
evidence: tools/test_rekenmachine.py, tools/test_tekens.py, tools/test_teksteditor.py
fixed in: e0cf558

## B469 [low] [fixed] When session.json could not be read, the unsaved texts next to it were deleted at the first letter
case: EDI-41   screen: Text editor, start   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Close the window with two unsaved texts, damage session.json, start the Text editor and type a letter
expected: The two texts are back
actual: One empty tab, no message, and after one letter the texts are gone from the disk
evidence: tools/test_teksteditor.py
fixed in: f69f6a8

## B470 [low] [fixed] The helper for VS Code's terminal did not keep the rights of settings.json, and stopped on half an emoji
case: EDI-42   screen: bugos-vscode-host (at sign-in, and after VS Code is installed)   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Give settings.json of VS Code the rights 600, or put "\ud83d" in a setting; sign in
expected: The host terminal is added; the rights and the other settings stay as they were
actual: The rights became 644; with half an emoji the helper stopped and left a temporary file
evidence: tools/test_dev_tools.py
fixed in: ef898fd

## B471 [low] [fixed] The Calculator's keys lay over each other at 200 percent on a Full HD screen
case: EDI-43   screen: Calculator   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Set the scale to 200 % on a Full HD screen and open the Calculator; or make the window in Scientific as narrow as it goes
expected: Every key is whole and free
actual: C, ± and % half under 7, 8 and 9 (16 pairs of keys); in a narrow Scientific window 15 pairs
evidence: tools/test_rekenmachine.py
fixed in: 28206b7

## B472 [high] [fixed] What you copied is gone when the app that you copied from closes
case: EDI44   screen: every app, Copy and Paste   build: b8b9187a   browser: BugOS 2026.12.21 (Fedora 44, KWin 6.8.4, Wayland)
steps: press Win+., choose an emoji, close the window, press Ctrl+V in another app (or the same with the Calculator, the Text editor, Files, any other app)
expected: the emoji is pasted, as on Windows and macOS
actual: nothing was pasted: the clipboard was empty as soon as the app had closed
evidence: shell/test/clipboard_test.cpp (tools/test_shell_dbus.sh); review/cpp/repro/B472.sh (real KWin, real apps)
fixed in: f53ab70

## B473 [medium] [fixed] 5 ^ 2 = gave 52 on a US-International, German or Belgian keyboard
case: EDI-45   screen: Calculator   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Settings > keyboard layout US-International (or German, Belgian); Calculator: type 5 ^ 2 Enter
expected: 25
actual: 52: the ^ was dropped without a word
evidence: tools/test_rekenmachine.py
fixed in: 81324c5

## B474 [low] [fixed] Signing out or shutting down with two Text editor windows stopped on a question
case: EDI-46   screen: Text editor, two windows   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Type something in two windows of the Text editor, then sign out
expected: Both windows close and are back after signing in
actual: "Save changes to 'Untitled'?", and the sign-out waits for the answer
evidence: tools/test_teksteditor.py; with the real KWin repro/EDI46.sh and repro/B474_one.sh
fixed in: 24bb681

## B475 [medium] [fixed] A recording was lost as a whole when the disk filled up while it ran
case: GAM-34   screen: Captures, recording   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: start a recording with little free space and keep it running until the disk is full
expected: the recording is saved up to that moment, and you hear why it stopped
actual: the whole file could not be played, and nothing had warned you
evidence: tools/test_captures.py
fixed in: 717fcb5

## B476 [low] [fixed] An accent key is shown as a strange sign on the shortcuts page
case: UIL04   screen: Settings > Devices > Keyboard shortcuts, "Change shortcut"   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. on a US international keyboard choose a new shortcut 2. press Win+Shift+6 (the accent key ^)
expected: "Win+^"
actual: "Win+" and a Khmer sign, the same one for every accent key; so two shortcuts with different accents look the same
evidence: tools/test_shortcuts.py
fixed in: 05885e0

## B477 [medium] [fixed] Photos: rotating a PNG opened through a shortcut replaced the shortcut, and the photo stayed as it was
case: found in the fix round   screen: Photos, Rotate   build: b8b9187   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Make a shortcut (symbolic link) to a PNG photo in another folder. 2. Open the shortcut in Photos and press Ctrl+R. 3. Look at the shortcut and at the photo.
expected: The photo itself is turned, and the shortcut still leads to it.
actual: The shortcut was replaced by a turned copy of the photo, and the photo itself was not turned. A crop with "Replace original" through a shortcut with another extension wrote the wrong kind of file.
evidence: tools/test_fotos.py and tools/test_knip.py "B477"
fixed in: 96590b1

## B478 [low] [fixed] Tooltips and messages showed a file name with a tag in it as HTML
case: found in the fix round   screen: Music, Videos, Photos, PDF, Snipping tool, Text editor, Terminal, Task Manager, Store, Settings, Disks, print window, file chooser   build: ee7a2e9   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Give a file or folder a name such as "<b>x</b> 2024.pdf". 2. Open it, and rest the mouse on it in the list of recent files, in a tab or in the sidebar of the Open window.
expected: The tooltip shows the name exactly as it is.
actual: Qt took the name for HTML: the tag was gone from the text and the rest was bold. In 167 places in the programs, the QML files and the scripts nothing ruled this out.
evidence: tools/test_edges.py "texts: Qt and the notifications take no name from outside for HTML" (goes over every program, library, QML file and script)
fixed in: ee49502

## B479 [medium] [fixed] Files did not show files whose name is not valid UTF-8, so a folder full of photos looked empty
case: found in the fix round   screen: Files, every folder; the Open and Save window; Archives (compress)   build: ee7a2e9   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Take a folder from an old Linux computer, an old zip or a camera with names such as "caf\xe9.jpg" (cp1252 or cp437 instead of UTF-8). 2. Open it in Files.
expected: Files shows that the files are there, and gives a way to use them.
actual: Files showed nothing at all: "This folder is empty". The Open window did the same. Compressing such a folder to zip fell over, a zip with a password stopped the program with a crash, and 7z left the files out without a word.
evidence: tools/test_files.py, tools/test_kiezer.py and tools/test_uitpakken.py "B479" (fail before), and the same three in the real image as an ordinary user
fixed in: e6f02e7

## B480 [medium] [fixed] Settings can save the choice before last when you change something twice in a moment

case: E-SET-order   screen: Settings, every choice, switch and slider   build: published image 2026.12.21   browser: -
steps: 1. Settings > Power, put the keyboard on "Sleep after" and hold an arrow key down for a second, or click two choices quickly after each other. 2. Look at what is marked, and at what is in powerdevilrc.
expected: the last one that you chose is saved, and the page shows what is saved.
actual: every change was saved in a thread of its own, side by side. In 2 of 24 rounds in the published image (with the real kwriteconfig6) an older choice was saved last, while the page showed the newer one. And a page that read its settings while a change was being saved could show the old value afterwards.
evidence: repro/order/order.py: 2 of 24 rounds wrong before, 0 of 60 after; tools/test_os_settings.py, the three B480 checks (all three fail on the code before).
fixed in: 64957bc

## B481 [medium] [fixed] Switch from Windows never set your Windows wallpaper in the BugOS desktop, and undo could not put the old one back
case: SET-29   screen: Switch from Windows; Undo everything   build: c96c04b0   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: in the BugOS desktop, plug in the drive made by BugOS Switch with the wallpaper on it and transfer; then press Undo everything
expected: the Windows wallpaper is the background; after undo the background is what it was
actual: 'It is in Pictures (Windows-achtergrond.jpg). Choose it in Settings > Appearance.' and the background stayed; undo said 'Choose your wallpaper in Settings > Appearance.'; in BugOS classic undo failed too when you had never chosen a background, or for a name with a space
evidence: tools/test_switch_slimmer.py; bugos-switch --zet and undo in the image
fixed in: 1a88a45

## B482 [medium] [fixed] Power said "Sleep after 15 min" in a virtual machine and on a PC that cannot sleep
case: DIS21   screen: Settings, Power   build: 38e75828   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Power with a new account in a virtual machine, or on a PC that cannot sleep
expected: Sleep on Never in the virtual machine, and no Sleep at all on a PC that cannot
actual: "15 min" at Sleep and "Sleep" at "When you close the laptop", while nothing ever happened
evidence: tools/test_os_settings.py, tools/test_power.py, repro/CANNOT_SLEEP.sh
fixed in: 2f8a690

## B483 [medium] [fixed] With two Bluetooth adapters the quick menu and Troubleshoot looked only at the newest one
case: NET-14   screen: Quick menu, Bluetooth tile; Settings, Troubleshoot   build: 5f144b1f   browser: BugOS 2026.12.22 (Qt 6.11, offscreen)
steps: use a computer with two adapters (a built-in one and a stick) with only the older one on, open the quick menu and Troubleshoot; turn both on and turn Bluetooth off in the quick menu; stop the Bluetooth service and run Troubleshoot
expected: On while one adapter is on, Off turns off both, and 'Not responding' when the service does not answer
actual: both said Off while headphones could play over the other adapter, Off left that adapter on, and a service that did not answer was 'Off' with a Turn on that could not work
evidence: repro/NET14.sh, tools/test_start_data.py, tools/test_help.py
fixed in: d45dd91

## B484 [high] [fixed] A form that you were filling in was emptied when another program touched the file
case: PDF01   screen: PDF reader, filling in a form   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a form, fill in some boxes and sign it, and let another program touch or replace the file (a sync program, a backup, a second download)
expected: your answers and marks stay, and the reader says that the file changed
actual: the file was loaded again and everything you had filled in was gone, without a question and without undo
evidence: tools/test_pdf.py
fixed in: f6313e1

## B485 [high] [fixed] Stamps, pen strokes, notes and highlights of others were not shown and not printed
case: PDF02   screen: PDF reader, page, page list, printing   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a PDF in which another program put a stamp, a note, a highlight or a drawn signature, and print it
expected: you see on the screen, in the page list and on paper what the other person put there
actual: the page looked empty at those places, on the screen and on paper, and nothing said so
evidence: tools/test_pdf.py
fixed in: 6ca9e6c

## B486 [high] [fixed] A digitally signed PDF looked unsigned, asked for your signature, and saving broke the signature without a word
case: PDF03   screen: PDF reader, form panel and Save   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a PDF with a digital signature in it, look at the page and the panel, add a note and save
expected: the signature is on the page, nothing asks you to sign there, and before saving you read that the signature will not be valid
actual: an empty blue box stood where the signature was, the panel said "1 thing left to do", a click put your own signature over it, and saving gave no warning
evidence: tools/test_pdf.py
fixed in: 676295f

## B487 [high] [fixed] A form that is only protected against changes had no boxes, and its answers were invisible
case: PDF04   screen: PDF reader, forms   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a form that opens without a password but is protected against changes, as banks and authorities publish them
expected: the boxes can be filled in, and what was filled in already is shown
actual: it opened as a flat page: no boxes, and the answers that were in it did not show
evidence: tools/test_pdf.py
fixed in: bfdf089

## B488 [high] [fixed] Some forms were saved without your answers, and without an error
case: PDF05   screen: PDF reader, Save, Keep it fillable   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a form whose fields are in groups (an address with street and city) and save it
expected: the answers are in the saved file
actual: BugOS said "Saved as", and the boxes in the saved file were empty
evidence: tools/test_pdf.py
fixed in: 2673b99

## B489 [medium] [fixed] Filling in "name" also filled in "partner.name" and "employer.name"
case: PDF06   screen: PDF reader, Save, Keep it fillable   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in only your own name in a form that also has a name for your partner and your employer, and save it
expected: only the box that you filled in changes
actual: all boxes whose name ends in the same word got your name
evidence: tools/test_pdf.py
fixed in: 2673b99

## B490 [high] [fixed] Two tick boxes of one question, "Yes" and "No": you clicked "No" and the saved form said "Yes"
case: PDF07   screen: PDF reader, forms and Save   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a form with a question that has the tick boxes Yes and No, click No, and save it, once fillable and once flattened
expected: No is ticked on the screen, in the saved form and on the flattened page
actual: both boxes were ticked on the screen, the saved form said Yes, and the flattened page had both ticks
evidence: tools/test_pdf.py
fixed in: 2673b99

## B491 [medium] [fixed] A signature on page 1 appeared on every page that shares its contents
case: PDF08   screen: PDF reader, Save   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a PDF in which several pages use one piece of contents (the same sheet three times), sign page 1 and save
expected: the signature is on page 1 only
actual: the signature was on all pages that share those contents
evidence: tools/test_pdf.py
fixed in: 3a2324a

## B492 [high] [fixed] Letters disappeared from names in a saved form: "Uğur Şahin" became "Uur ahin"
case: PDF09   screen: PDF reader, Save, Keep it fillable   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a name with Turkish, Polish, Greek or Chinese letters, save the form and open it in another program
expected: every letter is there
actual: the letters that the font of the form does not have were left out for everybody who got the form
evidence: tools/test_pdf.py
fixed in: 2673b99

## B493 [medium] [fixed] A form with an XFA part kept its old, empty answers there
case: PDF10   screen: PDF reader, Save, Keep it fillable   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a form made by Adobe that holds its answers twice (in the fields and as XFA), and save it
expected: every program shows the new answers
actual: only the ordinary fields had the new answers; the XFA part, which Adobe programs show, still had the old ones
evidence: tools/test_pdf.py
fixed in: 2673b99

## B494 [low] [fixed] Hidden fields of a form were shown, counted as to do, and ended up on the page with "Flatten"
case: PDF11   screen: PDF reader, forms   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a form with fields that its maker switched off, and save it flattened
expected: hidden fields stay hidden
actual: they were offered as boxes, the panel counted them as still to do, and flattening put their contents on the page
evidence: tools/test_pdf.py
fixed in: 56d9a1c

## B495 [low] [fixed] In a PDF whose crop box is larger than the page, everything you added was saved in another place
case: PDF12   screen: PDF reader, Save   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a PDF whose crop box is larger than its page, put a note on it and save
expected: the note is where you put it
actual: the note was shifted in the saved file, and the boxes of a form were next to their place on the screen
evidence: tools/test_pdf.py
fixed in: 891df5e

## B496 [medium] [fixed] A PDF of 1,000 pages took 570 MB more memory on a screen at 200 %, and every mouse move worked through all pages
case: PDF13   screen: PDF reader, page list and page   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a PDF of 1,000 pages or more on a screen at 200 %, and move the mouse over the page
expected: the memory does not grow with the number of pages, and moving the mouse costs next to nothing
actual: every page got its own empty picture in the page list, and each mouse move calculated the place of all pages
evidence: tools/test_pdf.py
fixed in: aea8b06

## B497 [medium] [fixed] Find said "2 of 2", but the word stayed below the edge of the window
case: PDF14   screen: PDF reader, Find   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: search for a word that stands low on a page, and press Next
expected: the page scrolls until you see the word
actual: the page went to its top, and the word stayed out of sight
evidence: tools/test_pdf.py
fixed in: 0aa9d82

## B498 [medium] [fixed] Ctrl with two fingers on a touchpad: one small movement zoomed from 100 % to 500 %
case: PDF15   screen: PDF reader, zooming   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: hold Ctrl and move two fingers a little on a touchpad
expected: the zoom follows your fingers in small steps
actual: every tiny movement counted as a whole step of the wheel, so one swipe zoomed to the end
evidence: tools/test_pdf.py
fixed in: 1d256a4

## B499 [critical] [fixed] Rotating a scan of several pages in Photos threw away all pages but one
case: PDF16   screen: Photos, Rotate and Crop   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a TIFF scan of several pages (or a moving picture) in Photos and press Rotate, or crop it and choose Replace original
expected: all pages stay in the file
actual: the file was written with only the first page in it; the other pages were gone for good
evidence: tools/test_fotos.py
fixed in: 6c2c62e

## B500 [critical] [fixed] Photos wrote the old picture over a photo that you had just changed in another program
case: PDF17   screen: Photos, Rotate and Crop   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a photo in Photos, change and save it in another program, and press Rotate in Photos
expected: Photos shows the new picture and rotates that one
actual: Photos wrote the picture that it still had in memory over the new one
evidence: tools/test_fotos.py
fixed in: 986ec05

## B501 [high] [fixed] Rotating an older JPEG compressed it again, and its date and camera were gone
case: PDF18   screen: Photos, Rotate   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: rotate a JPEG, TIFF or WebP photo without the mark for which side is up
expected: the picture itself stays the same, with its date and camera
actual: the photo was compressed again with some loss, and its date, place and camera disappeared
evidence: tools/test_fotos.py
fixed in: 545afae

## B502 [medium] [fixed] Photos with wide colours looked dull in Photos, in the strip and on paper
case: PDF19   screen: Photos, photo, strip, printing   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a photo in Display P3 or Adobe RGB, as newer iPhones and cameras make them
expected: the colours are converted for the screen and look as they should
actual: the numbers of the wide colours were shown as if they were sRGB, so every photo looked dull
evidence: tools/test_fotos.py
fixed in: 79e2006 8deb77d

## B503 [medium] [fixed] A Flatpak app printed all pages, although you chose pages 2-3 in the Print window
case: PDF-20   screen: Print window, from an app of the Store   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: print a finished document from an app that hands it over at once, and choose pages 2-3; the same with Save as PDF
expected: only pages 2 and 3 are printed or saved
actual: the choice went nowhere: every page came out, and every page was in the PDF
evidence: review/pdf/repro/PDF20.py, tools/test_print.py
fixed in: 27c1495

## B504 [medium] [fixed] The Print window came after two seconds, and froze for a second when you chose another printer
case: PDF-21   screen: Print window   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: press Ctrl+P in the Text editor on a computer that looks for printers on the network; choose another printer in the window
expected: the window is there at once and stays alive while CUPS looks around
actual: nothing happened for two seconds, and the window froze for one second at each other printer
evidence: review/pdf/repro/PDF21.py, tools/test_print.py
fixed in: 9f09a87

## B505 [medium] [fixed] "Both sides" and "Black and white" of Printer settings did nothing when you printed
case: PDF-22   screen: Print window; Settings, Printers and scanning   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: set a printer to both sides and black and white in Settings, and print from the PDF reader or an app of the Store
expected: the Print window starts with what the printer is set to, unless the app asks for something else or you change it
actual: the window started with one side and colour, and sent that to the printer
evidence: review/pdf/repro/PDF22.py, tools/test_print.py
fixed in: a876ed3

## B506 [medium] [fixed] A label printer got an A4 page, so the label came out tiny
case: PDF-23   screen: Print window   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: print an address label on a DYMO LabelWriter
expected: a page of the size of the label, and the printer hears which paper it is
actual: BugOS did not know the name of the paper: it made an A4 page and said nothing to CUPS, so the print came out at 40% of its size
evidence: review/pdf/repro/PDF23.py, tools/test_print.py, tools/test_native_printers.py
fixed in: aed3863

## B507 [low] [fixed] The Printers page showed an empty strip while it loaded, and "Nothing is waiting" before it had looked
case: PDF-24   screen: Settings, Printers and scanning   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: open the page while CUPS needs a second or more
expected: "Looking for printers…", and no word about the queue until it is known
actual: a card of 10 pixels without a row, and "Nothing is waiting" while a document could be waiting
evidence: review/pdf/repro/PDF24.py, tools/test_native_printers.py
fixed in: 0a1145c

## B508 [low] [fixed] When the printing system did not run, BugOS said that you had no printer
case: PDF-25   screen: Settings, Printers and scanning; Print window   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: stop CUPS (or let it hang) and open the page and the Print window
expected: "Printing is not available right now", with "Try again"
actual: "No printer yet", with the advice to add one, which then failed too
evidence: review/net/repro/B508.py (review/pdf/repro/PDF25.py that waits for the answer), tools/test_native_printers.py, tools/test_print.py
fixed in: d6ebf52

## B509 [low] [fixed] Cancel in "Which brand and model?" was answered with "BugOS has no software for this printer"
case: PDF-26   screen: Settings, Printers and scanning, Add a printer   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: add a printer that needs software, and press Cancel in the short list with software that fits
expected: back to the printers that were found
actual: the window said that there is no software and sent you to the website of the maker
evidence: review/pdf/repro/PDF26.py, tools/test_native_printers.py
fixed in: ea0f201

## B510 [medium] [fixed] Print Screen pressed twice froze the screen twice
case: PDF27   screen: Snipping tool, Print Screen   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: press Print Screen, and press it again while the screen is frozen
expected: one frozen screen, and Esc ends it
actual: the second press took a photo of the dimmed screen and froze that on top of the first; after Esc the first one was still there
evidence: tools/test_knip.py, tools/test_sneltoetsen.py, repro/KNIP_PRINT.py, ../pdf/repro/PDF27.py
fixed in: 3152fec

## B511 [medium] [fixed] Every screenshot left a program of 55 MB running, for up to an hour
case: PDF28   screen: Snipping tool, the notification "Screenshot"   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: take four screenshots one after the other and look in Task Manager
expected: one Snipping tool
actual: four of them, 221 MB together, for as long as their notifications were in the notification centre
evidence: tools/test_knip.py, tools/test_os_apps.py, ../pdf/repro/PDF28.py
fixed in: 3152fec

## B512 [high] [fixed] Drawing on a screenshot destroyed it when the disk was full, and nothing said so
case: PDF29   screen: Snipping tool, editor   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a screenshot in the editor, with a full disk, and draw a line on it
expected: the picture in the file stays whole, and a message says that the line was not saved
actual: the file was cut off after 8 KB and no message came
evidence: tools/test_knip.py, ../pdf/repro/PDF29.py
fixed in: 3111ede

## B513 [high] [fixed] "Save as…" of a screenshot on a full disk said nothing, or "saved", and broke the file you chose
case: PDF30   screen: Snipping tool, frozen screen and editor   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose a part of the frozen screen, Save as…, and choose a file to replace, with a full disk
expected: a message with the reason, and the file you chose is still whole
actual: the frozen screen came back without a word, or the snip was reported as saved; both times the file you chose was broken
evidence: tools/test_knip.py, ../pdf/repro/PDF30.py
fixed in: 8a21a1a

## B514 [high] [fixed] Rotating a TIFF on a full disk destroyed the scan, and nothing was said
case: PDF31   screen: Photos, Rotate   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: rotate a TIFF scan or a drawing on a disk that has no room left
expected: the file stays whole, and Photos says that it was not saved
actual: the file was cut off half way and could not be opened any more, and Photos said nothing
evidence: tools/test_fotos.py
fixed in: 6bad508

## B515 [high] [fixed] Save as PDF on a full disk said "Saved", but the file was cut off and the old one was gone
case: PDF-32   screen: Print window, Save as PDF (PDF reader, Text editor, Photos)   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: print to a PDF over an older file while the disk is full
expected: a message that saving did not work, and the old file as it was
actual: "Saved as out.pdf", with half a file that no program opens, and the old file was gone
evidence: review/pdf/repro/PDF32.py, tools/test_print.py
fixed in: d6d816d

## B516 [low] [fixed] One file with a "①" in its name, and no photo in that folder opened
case: PDF33   screen: Photos, opening a photo   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: put a file with a circled number in its name in a folder with photos, and open a photo there
expected: the photo opens
actual: Photos stopped with an error while sorting the names, and no photo in that folder opened
evidence: tools/test_fotos.py
fixed in: 1a1ab63

## B518 [low] [fixed] Photos said that it opens TGA pictures, but not the older kind
case: PDF35   screen: Photos, opening a photo   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open an older TGA picture, which has no signature at its end
expected: Photos opens it, as the kinds of files that it offers promise
actual: Photos said that the picture could not be read
evidence: tools/test_image.sh
fixed in: e95286d

## B521 [low] [fixed] The PDF reader without a document had no name in its title bar
case: PDF38   screen: PDF reader, title bar   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: start the PDF reader without a document
expected: the title bar says what program this is
actual: the title bar was empty
evidence: tools/test_pdf.py
fixed in: abbf88c

## B522 [low] [fixed] A saved PDF could only be read by you, and saving over a link replaced the link
case: PDF39   screen: PDF reader, Save   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: save a filled-in PDF in a folder that others use too, or over a file that is a link
expected: the new file has the same rights as every other new file, and the link stays a link
actual: the file could only be read by you, and the link was replaced by a file
evidence: tools/test_pdf.py
fixed in: a90732a

## B523 [medium] [fixed] Closing the tab while it printed: nothing was printed, and "Printing… page 4 of 12" stayed on the screen
case: PDF40   screen: PDF reader, printing   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: print a PDF of many pages, and close its tab while the pages are being sent
expected: the pages are printed, or the reader says that printing stopped
actual: nothing came out of the printer, and the message about printing stayed on the screen
evidence: tools/test_pdf.py
fixed in: a8f8e0d

## B524 [medium] [fixed] Scrolling through the form panel changed your answers
case: PDF41   screen: PDF reader, form panel   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: scroll through the form panel with the mouse wheel while the pointer is above a list of choices
expected: the panel scrolls
actual: the wheel changed the choice under the pointer, without a click
evidence: tools/test_pdf.py
fixed in: 562d846

## B525 [low] [fixed] Next in Photos went through the folder in another order than Files showed
case: PDF42   screen: Photos, Next and the strip   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a photo from Files in a folder with names as IMG_2, IMG_10 and a name with an accent, and press Next
expected: the next photo is the one that comes next in Files
actual: Photos sorted the names in another way than Files
evidence: tools/test_fotos.py
fixed in: 1a1ab63

## B526 [medium] [fixed] A form with one tick box without its own drawing could not be saved at all
case: PDF43   screen: PDF reader, Save, Keep it fillable   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a form with a tick box that leaves its drawing to the reader, and save it
expected: the form is saved with your answers
actual: saving stopped with "The answers could not be put into the form", also for all other answers
evidence: tools/test_pdf.py
fixed in: 2673b99

## B527 [low] [fixed] "Save as copy" on a full disk left a broken picture behind
case: PDF44   screen: Photos, Crop, Save as copy   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: crop a photo and choose Save as copy on a disk that has no room left
expected: Photos says that saving did not work, and nothing is left behind
actual: the message came, but a picture that cannot be opened stayed in the folder
evidence: tools/test_fotos.py
fixed in: af5a039

## B528 [low] [fixed] "The test page is on its way" while the printer was paused
case: PDF-45   screen: Settings, Printers and scanning   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: pause a printer and choose Print a test page
expected: "The printer is paused. The test page is waiting.", with "Resume printing"
actual: "The test page is on its way", while the page stayed in the queue
evidence: review/pdf/repro/PDF45.sh, tools/test_native_printers.py
fixed in: 7aed1a6

## B529 [low] [fixed] The four colours of the Snipping tool had no names
case: PDF46   screen: Snipping tool, frozen screen and editor   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: point at the four colours, or go to them with a screen reader
expected: Red, Black, Blue and Yellow
actual: the tooltip said "Colour" four times, and a screen reader "Colour #DE2F3E"
evidence: tools/test_knip.py, ../pdf/repro/PDF46.py
fixed in: aa945c9

## B530 [low] [fixed] "One screen" in the Snipping tool could not be finished without a mouse
case: PDF47   screen: Snipping tool, frozen screen   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: press Print Screen, go to "One screen" with Tab, press Space and then the arrow keys and Enter; also with two screens
expected: the arrow keys choose a screen and Enter takes it
actual: nothing happened until you clicked on a screen; with two screens Tab did not even reach the bar
evidence: tools/test_knip.py, repro/KNIP_KEYS.py
fixed in: a2cb705

## B531 [low] [fixed] Cropping in a small window: the buttons for the original and the copy were cut off
case: PDF48   screen: Photos, Crop   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: make the window of Photos small and choose Crop
expected: all buttons of the crop bar can be read and used
actual: "Replace original" and "Save as copy" were cut off
evidence: tools/test_fotos.py
fixed in: 58238ad 5d87c90

## B532 [low] [fixed] In a narrow window the page bar covered "Save as a new PDF"
case: PDF49   screen: PDF reader, filling in a form   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a form in a narrow window
expected: you can press Save as a new PDF
actual: the bar with the page number lay over the button
evidence: tools/test_pdf.py
fixed in: 3fafa23

## B533 [low] [fixed] Printing a large drawing on A4 took 670 MB, and a map gigabytes
case: PDF50   screen: PDF reader, printing   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: print a PDF with a very large page (a drawing or a map) on A4 paper
expected: the page is drawn as big as it gets on paper
actual: the page was drawn at its own full size first and then made smaller
evidence: tools/test_pdf.py
fixed in: 843de3e

## B534 [medium] [fixed] New > "In 3 seconds" never came when you copied something in another program meanwhile
case: PDF51   screen: Snipping tool, editor   build: aadcf899   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: choose New > In 3 seconds in the editor, and copy a word in another program while it waits
expected: the screen freezes after 3 seconds
actual: the Snipping tool stopped by itself: no photo, no message, and the editor with your last snip was gone
evidence: tools/test_knip.py, ../pdf/repro/PDF51.py
fixed in: c13db48

## B535 [medium] [fixed] You moved the PDF while you filled it in, and your answers could no longer be saved
case: PDF52   screen: PDF reader, Save   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a form, move or rename the file meanwhile, and save
expected: your answers are saved
actual: saving said that the PDF could not be read, and your answers were lost with the tab
evidence: tools/test_pdf.py
fixed in: f6313e1

## B536 [low] [fixed] The Print window offered "Colour" for a printer that only prints black and white
case: PDF-53   screen: Print window   build: aadcf899   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: open the window for a black-and-white laser printer
expected: no row for colour
actual: the row was there, set to "Colour"
evidence: review/pdf/repro/PDF53.sh, tools/test_print.py, tools/test_native_printers.py
fixed in: 6d5247f

## B537 [high] [fixed] Music stopped with a crash when you added a folder while it was still looking for music
case: MED-01   screen: Music, Folders, Add folder   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Music, and choose Folders, Add folder while the side bar still says 'Looking for music…'
expected: the folder is added, and its songs come in the list
actual: the window was gone (abort), and so was what you had put in the queue since the last save; removing a folder did the same
evidence: tools/test_muziek.py; review/media/repro/MED01.py
fixed in: 5ba816b

## B538 [medium] [fixed] A song you opened from Files started in the middle
case: MED-02   screen: Music, a song opened from Files   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: close Music at 1:00 in a song, then double-click another song in Files
expected: the song starts at its beginning
actual: it started at 1:01, the place where you were in the other song; a song shorter than that was over at once
evidence: tools/test_muziek.py; review/media/repro/MED02.py
fixed in: 95f1e73

## B539 [high] [fixed] After a film the screen never turned off or locked by itself while Videos was open
case: MED-03   screen: Videos, a film that is paused   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: play a film, pause it, and walk away
expected: the screen turns off and the computer locks after the time in Settings
actual: the screen stayed on and the computer never locked until Videos was closed; KWin refused the request to end 'keep the screen on', because its number had the wrong type, and nobody looked at the answer
evidence: tools/test_videos.py; review/media/repro/MED03.py
fixed in: 6409208

## B540 [medium] [fixed] Sorting on memory put programs above 2 GB at the bottom
case: MED-04   screen: Task Manager, Processes and Details   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: run a virtual machine of 12 GB, a game of 6 GB and a music player; click the heading Memory
expected: the virtual machine first, then the game, the music player last
actual: game 6,000 MB, browser 1,500 MB, editor 700 MB, music 50 MB, virtual machine 12,000 MB, video 3,000 MB
evidence: tools/test_task_manager.py; seen right in the image
fixed in: 4c51cf5

## B541 [high] [fixed] End task on Processes: a program that did not answer stayed open, and nothing was said or offered
case: MED-05   screen: Task Manager, Processes   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open Task Manager (it opens on Processes), choose a program that hangs, End task, wait
expected: after a few seconds the page says that the program is still open, with Force close
actual: 'Closing ...' for six seconds, then nothing; the message and Force close were on the Overview, a page you were not looking at
evidence: tools/test_task_manager.py, tools/test_native_tools.py
fixed in: f9dd3f3

## B542 [medium] [fixed] End process tree said 'stopped' while the program still ran
case: MED-06   screen: Task Manager, Processes   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: right-click a program that does not listen, End process tree
expected: it says that the program still runs, with Force close
actual: 'Hungapp: 1 process stopped.' in green, and no way to force it
evidence: tools/test_task_manager.py
fixed in: f5c29bf

## B543 [medium] [fixed] Set priority changed one thread of the program, and said that it worked
case: MED-07   screen: Task Manager, Processes and Details   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: right-click a game or a video converter, Set priority, Low
expected: the whole program gets a low priority
actual: nice value of its five threads: 19, 0, 0, 0, 0; the threads that do the work kept their priority
evidence: a check with a real program; since B607 the priority no longer goes through the threads, so that check is gone
fixed in: 7635c73

## B544 [medium] [fixed] Close and End task did nothing for a program in the tray
case: MED-08   screen: Task Manager, Overview and Processes   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: close the window of Steam or Discord (it stays in the tray), choose it in Task Manager, Close
expected: the program is asked to stop, and stops
actual: it was never asked; then 'Chat is still open ... look at that window', while there was no window
evidence: tools/test_task_manager.py (the KWin script with KWin's window list), tools/test_image.sh; tried with the real KWin
fixed in: 1c09754

## B545 [medium] [fixed] A game in BugOS's own gamescope made Steam 'Part of BugOS': nothing could be closed
case: MED-09   screen: Task Manager, Overview, Processes and Details   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: start a game in Steam with bugos-scope -- %command%, open Task Manager while it hangs
expected: Steam has Close and Force close, the game has End task
actual: 'Part of BugOS' under Steam, no Close, no Force close, End task grey (gamescope's own Xwayland was taken for a part of BugOS)
evidence: tools/test_task_manager.py, also that the real parts of BugOS stay protected
fixed in: f3fe310

## B546 [medium] [fixed] Closing Task Manager while a service starts: frozen for 12 seconds, then a crash
case: MED-10   screen: Task Manager, Services   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Services, choose a service, Start, leave the password window open and close Task Manager
expected: the window goes away at once, the program ends quietly
actual: the window stands still for 12 seconds, then the program ends with an abort (a crash report in the journal)
evidence: tools/test_task_manager.py runs the real program and closes it; tried in the image
fixed in: 56d5bfa

## B547 [low] [fixed] Start on some services restarted the computer at once
case: MED-11   screen: Task Manager, Services   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Services, choose selinux-autorelabel or dnf5-offline-transaction, Start, type the password
expected: Start is off, as for the services that restart or turn off the computer
actual: the computer restarted, work that was not saved was lost
evidence: tools/test_task_manager.py
fixed in: 4e81cf9

## B548 [high] [fixed] One song whose file name is not UTF-8 froze Music at every start, and nothing was saved any more
case: MED-12   screen: Music   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: put a song from an old disk or an old zip in the Music folder, with a name such as Café.mp3 that is not in UTF-8, and open Music
expected: the song is in the list, and Music works
actual: the window stopped answering a few seconds after every start, and the library, the settings and the queue were never saved
evidence: tools/test_muziek.py, tools/test_videos.py; review/media/repro/MED12.py
fixed in: 94f6b68

## B549 [medium] [fixed] Renaming a playlist could throw another playlist away without a question
case: MED-13   screen: Music, Playlists, Rename   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: have two playlists, 'party' and 'Party', and rename 'party' to 'Party'
expected: Music says that there is a playlist with this name
actual: the other 'Party' was gone with its songs, and Music said nothing
evidence: tools/test_muziek.py; review/media/repro/MED13.py
fixed in: 4a79ced

## B550 [medium] [fixed] A very large playlist was cut off, and the next change saved the cut list
case: MED-14   screen: Music, a playlist   build: e26e7006   browser: BugOS source (Qt 6.12, offscreen)
steps: save a queue of 40,000 songs as a playlist, then remove one song from it
expected: the playlist has 39,999 songs
actual: Music read back 34,791 songs, and after the change more than 5,000 songs were gone from the file for good, without a word
evidence: tools/test_muziek.py; review/media/repro/MED14.py
fixed in: e88c960

## B551 [low] [fixed] A song title with a line break made songs that do not exist, more at every change
case: MED-15   screen: Music, a playlist   build: e26e7006   browser: BugOS source (Qt 6.12, offscreen)
steps: add a song that has a line break in its title to a playlist, four times
expected: the playlist has four songs
actual: it had 14: the second half of the title was read as a song, and every change added more of them
evidence: tools/test_muziek.py; review/media/repro/MED15.py
fixed in: f456286

## B552 [medium] [fixed] An old Windows playlist: songs with ’ – or … in their name were left out without a word
case: MED-16   screen: Music, a playlist from Windows   build: e26e7006   browser: BugOS source (Qt 6.12, offscreen)
steps: open an .m3u playlist of Winamp with Café.mp3, Don’t Stop.mp3, One – Two.mp3 and Wait… what.mp3 in it
expected: all four songs are in the list
actual: only Café.mp3 was there
evidence: tools/test_muziek.py; review/media/repro/MED16.py
fixed in: 86297e7

## B553 [low] [fixed] A playlist with a line that begins with '~Name/' kept Music from opening
case: MED-17   screen: Music, a playlist opened from Files   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: double-click a playlist that names a song in a folder called '~Name'
expected: Music opens and plays the playlist
actual: nothing happened: Music stopped before its window was there
evidence: tools/test_muziek.py; review/media/repro/MED17.py
fixed in: 2cd26fb

## B554 [medium] [fixed] Full disk: buttons in Music did nothing without a word, or said that it worked
case: MED-18   screen: Music, a playlist and Radio   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: on a full disk press Remove from playlist, Move down and Keep in My stations
expected: Music says that the change could not be saved
actual: the first two did nothing and said nothing; the last said '... is now in My stations.' while nothing was saved
evidence: tools/test_muziek.py; review/media/repro/MED18.py
fixed in: 8afe827

## B555 [medium] [fixed] The space bar did not pause after you double-clicked a song
case: MED-19   screen: Music, Songs   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: double-click a song, then press the space bar
expected: the song pauses, as the button says: 'Pause (space)'
actual: nothing happened, because the list took the key for itself
evidence: tools/test_muziek.py; review/media/repro/MED19.py
fixed in: 0e485d3

## B556 [medium] [fixed] A file that did not play once did nothing at all the next time, also when it was complete by then
case: MED-20   screen: Videos and Music   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a film that is still being copied, wait until the copy is complete, and open it again
expected: the film plays
actual: a black window without a message, until you started the program again; Music did the same with a song. The first repair of this broke Continue watching; repaired in the same round
evidence: tools/test_muziek.py, tools/test_videos.py; review/media/repro/MED20.py
fixed in: fb306f3 cded210

## B557 [medium] [fixed] Videos took half a megabyte of memory for every film, also for the ones you did not see
case: MED-21   screen: Videos, the overview   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Videos with 1,000 films
expected: memory for the films on the screen only
actual: 529 MB, and the window did nothing else for 1.2 seconds each time the overview was filled
evidence: tools/test_videos.py; review/media/repro/MED21.py
fixed in: 9937fb1

## B558 [medium] [fixed] A folder that you added while Videos was still looking did not show up
case: MED-22   screen: Videos, Add folder   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Videos and add a folder while it still looks for videos
expected: the films of that folder come in the overview
actual: the folder was in the list of folders, but its films did not come until you started Videos again
evidence: tools/test_videos.py; review/media/repro/MED22.py
fixed in: 3934d00

## B559 [medium] [fixed] 'Busy 0% of the time' while the second disk works flat out
case: MED-23   screen: Task Manager, Overview and Performance   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: a computer with two disks; let the second one read or write all the time
expected: Disk says how busy the busiest disk is now
actual: 'busy 0% of the time': the disk that did most since the computer started hid the others
evidence: tools/test_task_manager.py
fixed in: 7a40574

## B560 [medium] [fixed] With a VPN every download counted twice, and the VPN was called 'Ethernet'
case: MED-24   screen: Task Manager, Overview and Performance   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: connect Proton VPN, Tailscale or a WireGuard profile with a name of its own, and download something
expected: the speed of the download, and only the real adapters on Performance
actual: nearly twice the speed (10 MB became 19 MB/s), and a page 'Ethernet (proton0)'
evidence: tools/test_task_manager.py, with a virtual machine, a phone on USB and Bluetooth and a mobile modem
fixed in: ca3ea23

## B561 [low] [fixed] The memory bar called shared memory 'Standby (cache)'
case: MED-25   screen: Task Manager, Performance, Memory   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: start a game or a virtual machine that uses a lot of shared memory, look at the bar
expected: it counts as in use, the same number as 'In use' on the page
actual: 400 MB of shared memory more: 'In use' on the page + 395 MB, in the bar - 6 MB, and Standby (cache) + 400 MB
evidence: tools/test_task_manager.py, tools/test_hardware.py
fixed in: b6a6d3f

## B562 [low] [fixed] With USB disks 'Disk 2' stood there twice, and a new disk had the name of the one before
case: MED-26   screen: Task Manager, Performance   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: pull a USB stick out, put another one in; then put a third one in that gets the same name (sda)
expected: every disk has its own number and its own name
actual: Disk 0, Disk 2, Disk 2; the Seagate disk was called Kingston DataTraveler
evidence: tools/test_task_manager.py
fixed in: 21e6613

## B563 [low] [fixed] Services showed services that do not exist, with a Start that could never work
case: MED-27   screen: Task Manager, Services   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: look for network, ntpd or nfs-server in the list, choose it, Start
expected: only services that exist; Start is off for one that is disabled, and says so
actual: 'Couldn't start the service.', always
evidence: tools/test_task_manager.py
fixed in: 6de461a

## B564 [medium] [fixed] A radio station, a song or a command line with a tag in it made Music and Task Manager read until the memory was full
case: MED-28   screen: Music, Radio and the song that plays; Task Manager, Details; the tray in the taskbar   build: ee7a2e9   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: 1. Search in Music for a radio station whose address holds <img src="/dev/zero"> (or play a song with that in its title, or run a program with it in its command line). 2. Rest the mouse on it.
expected: The tooltip shows the text as it is.
actual: The program read /dev/zero until the memory was full, and was gone. The taskbar had the same with a style sheet in the tooltip of an app in the tray. A notification showed a link that stood in the name of a download, a phone or a drive.
evidence: review/media/repro/MED28.py (fails before, passes now, in the image), tools/test_edges.py "texts: …", shell/test/systeemvak_test.cpp "a tooltip does not read a file that its text points to"
fixed in: ee49502

## B565 [low] [fixed] The first search of a large music collection started again from zero when you closed Music
case: MED-29   screen: Music, the first start   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Music with a large collection on a slow drive, close it before the search is ready, and open it again
expected: songs show while the search runs, and the next start goes on where it stopped
actual: the window stayed empty until one start lasted long enough, and every start read the same files again
evidence: tools/test_muziek.py; review/media/repro/MED29.py
fixed in: 0ff6060

## B566 [medium] [fixed] The window of Music froze for good when a network drive did not answer
case: MED-30   screen: Music, with music on a network drive   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: play a song from a network drive, close Music, switch the drive off, and open Music
expected: the window works, so that you can play other music, listen to the radio or remove the folder
actual: a second after the start the window stood still for good; only a forced close helped
evidence: tools/test_muziek.py; review/media/repro/MED30.py
fixed in: 44504fe

## B567 [medium] [fixed] The drive with your music was gone for a moment, and Music ran through the whole queue
case: MED-31   screen: Music, a queue from a USB drive   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: play song 3 of 400 from a USB drive, pull the drive out, put it back, and press Play
expected: Music says that the songs cannot be reached, stays at song 3, and plays it when the drive is back
actual: within 11 seconds it was at song 400, after 397 messages, and Play did nothing when the drive was back
evidence: tools/test_muziek.py; review/media/repro/MED31.py
fixed in: 618c90a

## B568 [medium] [fixed] Names of languages and countries were in the wrong language
case: MED-32   screen: Videos, CC; Music, Radio   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open CC for a film with subtitles next to it and two languages of sound, and Radio in Music, once in English and once in Dutch
expected: English names in English, Dutch names in Dutch
actual: in English 'Duits' and 'Engels' for the subtitles; in Dutch 'Dutch' and 'German' for the sound and 'Populair in Netherlands' in Radio
evidence: tools/test_videos.py, tools/test_muziek.py (Radio in Dutch); review/media/repro/MED32.py
fixed in: 85cf10b

## B569 [low] [fixed] The command line of a script showed two lines from its middle
case: MED-33   screen: Task Manager, Details   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: run a script with several lines (bash -c), look at its row on Details
expected: the row shows how the command begins
actual: two lines from halfway the script, so you could not see which program it is
evidence: tools/test_task_manager.py
fixed in: 6ddaf25

## B570 [medium] [fixed] Without a mouse you could not go to another place in a song, and lists in Music and Videos had no name
case: MED-34   screen: Music, the bar with the time; the lists of Music and Videos (the cards of Task Manager: see the list of rev-qml)   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: go through Music with Tab, and listen to its lists and the overview of Videos with a screen reader
expected: Tab comes to the position in the song and the arrow keys change it, and each list says what it is
actual: Tab never came to the position, and a screen reader said only 'list' for songs, albums, artists, the queue, playlists, stations and films; the position itself was said in milliseconds (83416), a new number 15 times a second
evidence: tools/test_muziek.py, tools/test_videos.py, tools/test_accessible_names.py; review/media/repro/MED34.py
fixed in: fa1050a 5201068 2f155bf

## B571 [low] [fixed] Subtitles from a .vtt file showed '&gt;&gt;' and '&nbsp;'
case: MED-35   screen: Videos, subtitles   build: e26e7006   browser: BugOS source (Qt 6.12, offscreen)
steps: play a film with subtitles that were downloaded from YouTube
expected: >> Tom & Jerry
actual: &gt;&gt; Tom &amp; Jerry
evidence: tools/test_videos.py; review/media/repro/MED35.py
fixed in: addb3e3

## B572 [medium] [fixed] Your place in a film was only saved when Videos closed
case: MED-36   screen: Videos, Continue watching   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: watch a film for half an hour, and let the battery run empty
expected: the film goes on where you were
actual: it started from the beginning, because the place was in memory only
evidence: tools/test_videos.py; review/media/repro/MED36.py
fixed in: 7474401

## B573 [low] [fixed] Full disk: Videos left a hidden file behind at every try to save
case: MED-37   screen: Videos (Music did the same with a playlist)   build: e26e7006   browser: BugOS source (Qt 6.12, offscreen)
steps: use Videos on a full disk, then look at the hidden files in ~/.config/bugos
expected: nothing is left behind
actual: a file such as .103mn1je.tmp for every time that saving failed, for good
evidence: tools/test_videos.py, tools/test_muziek.py; review/media/repro/MED37.py
fixed in: ce2c732

## B574 [low] [fixed] A Dutch message with an English half, and the wrong advice for a file that was empty or gone
case: MED-38   screen: Videos, a video that does not play   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: in Dutch, open an empty file, a text file with the name of a film, and a film that is gone
expected: a message in Dutch that says what is wrong
actual: '... speelt niet af (Could not open file). VLC uit de Winkel kan soms meer soorten video aan.' for all three
evidence: tools/test_videos.py; review/media/repro/MED38.py
fixed in: 12bf8a7

## B575 [low] [fixed] Another film under the same name started in the middle
case: MED-39   screen: Videos, Continue watching   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: watch half of a recording of 10 minutes, put another one of 15 minutes there under the same name, and open it
expected: it starts at its beginning
actual: 'Resumed at 4:57' in a film that you never saw
evidence: tools/test_videos.py; review/media/repro/MED39.py
fixed in: 032258c

## B576 [low] [fixed] A remote control always saw Music at 100 % and could not change the volume
case: MED-40   screen: Music, with KDE Connect on a phone   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set the volume of Music to 30 %, then look at the slider on the phone and move it to 50 %
expected: the phone shows 30 %, and Music goes to 50 %
actual: the phone showed 100 %, and its slider did nothing
evidence: tools/test_mpris.py; review/media/repro/MED40.py
fixed in: 0b6dafb

## B577 [low] [fixed] Task Manager said 17 GB for a computer with 16 GB of memory
case: MED-41   screen: Task Manager, Overview, Processes and Performance   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open Task Manager on a computer with 16, 32 or 64 GB of memory
expected: as on the box and in Settings, About: 16, 32, 64 GB (of which Linux can use 15.5, 31.3, 62.7 GB)
actual: 17 GB, 34 GB, 67 GB
evidence: tools/test_task_manager.py
fixed in: 6428eaa

## B578 [low] [fixed] The length of .aac songs was a random number
case: MED-42   screen: Music, Songs   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Music with three .aac songs of 4:00
expected: 4:00 for each of them
actual: 4:28, 5:54 and 3:43. The first repair needed 9 seconds for a file of 16 MB with only the byte 0xFF in it; repaired in the same round
evidence: tools/test_muziek.py; review/media/repro/MED42.py
fixed in: 33f4bba 59db824

## B579 [low] [fixed] What was grey in the menu of a program did not say why
case: MED-43   screen: Task Manager, Processes and Details   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: right-click a part of BugOS, put the mouse on 'Set priority'
expected: a few words that say why it is grey
actual: nothing ('Set priority' on a program with several processes was grey too; that works since B607)
evidence: tools/test_task_manager.py
fixed in: 59bee47 3dd8169

## B580 [medium] [fixed] Processes let you end parts of BugOS that Services protects
case: MED-44   screen: Task Manager, Processes, Details and Overview   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: Processes, choose bugos-display-revert under Background processes
expected: End task is off: Part of BugOS, as on Services
actual: End task was on for 11 services of BugOS; and 'Bugos-drive-notify' stood between the open programs
evidence: tools/test_task_manager.py walks all services and autostart files of BugOS
fixed in: 33cae93

## B581 [low] [fixed] Above 100 % the covers in Music were blurred, and the note of an album without a cover was off its middle
case: MED-45   screen: Music, Albums   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: set the screen to 150 % or 200 %, and open Albums in Music
expected: sharp covers, and the note in the middle
actual: the covers were made for 100 % and then enlarged, and the note stood 14 to 26 pixels up and to the left
evidence: tools/test_muziek.py; review/media/repro/MED45.py
fixed in: 7f10383

## B582 [low] [fixed] After an album of the queue was removed, Music went on somewhere in the next album
case: MED-46   screen: Music, the queue   build: e26e7006   browser: BugOS source (Qt 6.12, offscreen)
steps: close Music at song 7 of an album, remove that album, and open Music
expected: Music is ready at the first song of the next album
actual: it was ready at song 7 of the next album, at the time where you were in the old song
evidence: tools/test_muziek.py; review/media/repro/MED46.py
fixed in: 8ebe853

## B583 [low] [fixed] A job in the background still wrote to Task Manager's window after that window was gone
case: MED-47   screen: Task Manager, Services   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: close the window while the list of services is still being read, in a process that goes on (the layout test)
expected: nobody gets the answer
actual: RuntimeError: Internal C++ object (Pagina) already deleted, in the output of the layout test
evidence: tools/test_task_manager.py
fixed in: 56d5bfa

## B600 [medium] [fixed] An open page of Settings did not follow what changed outside it
case: DIS22   screen: Settings: Notifications, Display, Power, Accessibility, Home   build: bfdf089b   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open Notifications and turn Do not disturb on in the quick menu; the same with Night light, the brightness keys, the power mode and the charger
expected: the open page shows it
actual: the page kept the old value, also after you went to another window and back
evidence: tools/test_settings_follow.py, repro/DIS22.py, repro/DIS22_screens.py
fixed in: 357732c

## B601 [high] [fixed] An error in a background thread froze the whole program for good
case: MED-12 (found with it)   screen: every program that works in the background, such as Files, Photos, Backup and Archives   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: let something go wrong in such a thread that the program does not expect
expected: the error is in the journal, and the window works
actual: with PySide6 6.11 of the image the window stood still for good, without a word; PySide6 6.12, on which the tests run, goes on, so no test saw it
evidence: tools/test_edges.py
fixed in: 07b27ef

## B602 [medium] [fixed] In KDE programs you can hardly see the tick or dot of a check box or radio button in three contrast themes
case: UIL02   screen: any KDE program (check boxes, radio buttons)   build: f2b92e0e   browser: BugOS 2026.12.21 (Kvantum 1.1.6, Plasma 6.8.4, offscreen)
steps: choose the contrast theme Aquatic, Dusk or Night sky and look at a check box that is on, in a KDE program or a Plasma part
expected: a clear tick or dot on the accent colour, and a clear edge around an empty box in every theme
actual: a white tick on a light accent (1.4:1, 1.4:1 and 2.2:1); an empty box had a faint edge (KDE programs 1.5:1 in light and 1.6:1 in dark; Plasma 1.4 to 1.9:1 in every theme)
evidence: tools/test_contrast_themes.py
fixed in: 9ff4e50

## B603 [low] [fixed] In Videos the buttons "From the start" and "Open another video" are square, while every other button is round
case: UIL02   screen: Videos > a video that does not play; Videos > a video you saw before; Backup and Switch > a question   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a video that does not play, or a video that you stopped halfway before
expected: buttons with round ends, 32 px high
actual: square buttons of 30 px high; the same in the question windows of Qt itself (Backup, Cloud backup, Switch)
evidence: tools/test_videos.py, tools/test_native_layout.py
fixed in: e343d48 5c38341 e5e667f

## B604 [low] [fixed] A card on Performance did not grow when its text got another line
case: B304   screen: Task Manager, simple view, Performance   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open Performance (the cards are laid out again when the first facts come), then let a card get a longer text
expected: the card grows, and shrinks again with a shorter text
actual: the card stayed 43 px too low, the name was cut off (the texts of today keep their number of lines, so nobody has seen it yet)
evidence: tools/test_task_manager.py; tried in the image
fixed in: c7dbd51

## B605 [medium] [fixed] A label printer had only one label to choose from
case: PDF-23   screen: Print window; Settings, Printers and scanning, Printer settings   build: f0079320   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: choose another label for a DYMO LabelWriter 400, in the Print window or in Printer settings
expected: all labels of the driver, with the names of the maker
actual: only the label that the printer was set to was in the list
evidence: tools/test_native_printers.py, tools/test_print.py
fixed in: ea1f81b

## B606 [low] [fixed] BugOS explains itself like a person, and calls one thing by several names

case: E-WORDS   screen: Files, Task Manager, Disks, the Store, the PDF reader, question windows   build: published image 2026.12.21   browser: -
steps: read the texts of the apps next to each other, in English and in Dutch.
expected: the short, standard words of an operating system, the same in every app: "Startup apps", "item", "sign in".
actual: "Nothing extra starts. Good: your computer is ready quickly.", "Starts when you log in" with two lines of advice under it, a little story under every row of the storage page, two sentences in Disks about what the window is for, and "2 dingen gekopieerd" where English said "2 items copied". Files put most of these sentences together from parts, so a translator never saw them.
evidence: tools/test_edges.py now reads all texts of t() and tr() and names the wording that does not belong in an operating system; tools/test_files.py goes over the messages with one and with two items.
fixed in: c9b00bd 856a094 cc0c200 7996462 f9356e8

## B607 [medium] [fixed] Set priority made no difference between two programs
case: B543   screen: Task Manager, Processes and Details   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: let two programs keep the processor busy, right-click one of them, Set priority, Low; then High
expected: at Low it leaves the processor to the other program, at High it gets most of it
actual: both kept the same share (258 and 251 processor ticks with one at Low, 290 and 303 with one at High), and High asked for the administrator password
evidence: tools/test_task_manager.py with tools/fake_user_systemd.py; with the real systemd and uresourced: review/qml/repro/B607.py
fixed in: 240d44b

## B608 [medium] [fixed] Updates and backups in the background take processor time from what you do

case: E-BACKGROUND   screen: any program that needs the processor, for example a game or a video that is made   build: published image 2026.12.21, in a virtual machine   browser: -
steps: 1. Start four programs that keep four processors busy. 2. Let BugOS look for updates, install a program in a box, or make a cloud backup.
expected: work in the background only takes what is left.
actual: an update took 69 percent of a processor from the four programs. The services had Nice=19, but that only counts between the processes of one service. The update of BugOS itself runs in a service of rpm-ostree and a program in a box in a part of your own session, both with the ordinary share.
evidence: measured in the virtual machine with the real systemd, rpm-ostree and podman: 69 percent before, 2 percent after, and with nothing else to do as fast as before; tools/test_os_system.sh, tools/test_package.sh.
fixed in: 602ec98

## B609 [low] [fixed] The bar for filling in did not fit in a narrow window
case: found while fixing   screen: PDF reader, filling in a form   build: aadcf89   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: fill in a form in a window of 520 to 1000 pixels wide (half of a laptop screen is 683), and choose the tools in turn
expected: you can read or recognise every button, and the bar keeps its height
actual: names were cut off, the explanation lay over Stop, and the bar grew from 44 to 72 pixels and back
evidence: tools/test_pdf.py
fixed in: c453c9a c047b20

## B610 [low] [fixed] Two fingers on a touchpad: a short swipe with Ctrl zoomed the Text editor from 100 % to 300 %, the Terminal scrolled too fast, and the volume in Videos went to 100 %
case: EDI-47   screen: Text editor, Terminal and Videos, on a laptop with a touchpad   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Hold Ctrl and swipe a short way with two fingers over the text; scroll slowly with two fingers in the Terminal; swipe over the picture in Videos
expected: One step for as much as one notch of a mouse wheel: 10 % of zoom, three lines in the Terminal, 5 % of volume
actual: Every small movement was a whole step, and a program such as htop in the Terminal got three clicks for one notch
evidence: tools/test_teksteditor.py, tools/test_terminal.py, tools/test_videos.py
fixed in: 6a9af19 3e3a7e2 7ed1ecb

## B611 [low] [fixed] After = in the Calculator, a screen reader was not told the answer
case: EDI-48   screen: Calculator, with the screen reader (Orca) on   build: f971119   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Type 12+3 and press Enter
expected: The screen reader says "15", and for 1/0 "Cannot divide by zero"
actual: It says "return" and nothing about the answer
evidence: tools/test_rekenmachine.py
fixed in: d6a0404

## B612 [medium] [fixed] A message from Discord, Telegram or Firefox showed no picture of who wrote it
case: CPP22   screen: notifications   build: 7f76ce3d   browser: BugOS 2026.12.21 (Qt 6.11, libnotify 0.8.9)
steps: get a message from an app that sends the picture of the sender with its notification
expected: the picture of the sender on the card
actual: the icon of the app, or no icon at all
evidence: shell/test/meldingen_test.cpp, tools/test_shell.py, review/cpp/repro/B612.sh
fixed in: f1b7ad9

## B613 [low] [fixed] The helper for the test computer takes a late answer for the answer to its next question

case: E-VMAGENT   screen: none, tools/vm_agent.py (the workflow that tests an update)   build: 0a48864f   browser: -
steps: give a command that takes longer than the time it gets, and then the next command.
expected: the late answer is thrown away, and the next command gets its own answer.
actual: "TypeError: 'int' object is not subscriptable", with every command from then on.
evidence: tools/test_vm_agent.py plays the other side with two late answers.
fixed in: 32ffa7a

## B614 [low] [fixed] The Print window forgot the label or photo paper that you chose for the last print from the same app
case: found while B605 was checked   screen: Print window   build: 425cc433   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: print from a GTK app on another label than the one the printer is set to (or on 10 x 15 cm photo paper of a printer that calls it Photo4x6), and print again
expected: the window starts with the paper of the last print; for an app that never printed with the printer's own paper
actual: the window started with the printer's own paper again: the second photo came out on A4
evidence: review/net/repro/B614.sh (the real GTK 3 and 4, the real CUPS with the driver of a DYMO LabelWriter 400), tools/test_print.py
fixed in: 7d7ed71 7bedeb8

## B615 [low] [fixed] On a very slow computer the taskbar asks for its status again while the last question still runs

case: E-SLOW   screen: taskbar   build: 0a48864f, in a virtual machine without hardware support   browser: -
steps: start BugOS on a computer where one read of the status takes longer than a minute, and count the programs that read it.
expected: one at a time.
actual: a new one started every minute on top of the others: eleven ran at once, and made each other slower still.
evidence: tools/test_shell.py: three at once before, one now.
fixed in: 56e3d72

## B616 [low] [fixed] In Videos the button for the next episode is squeezed, so its words are cut off
case: UIL02   screen: Videos > the end of an episode in a folder with more episodes   build: f2b92e0e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open a folder with episodes and watch the first one to the end
expected: a button "Next: ..." with readable words
actual: the button is 17 of its 32 px high and its words are cut off
evidence: tools/test_videos.py
fixed in: 421b7e9

## B617 [low] [fixed] Plasma's switch, slider and progress bar run from red to the accent in a contrast theme, and the knob of a switch is lost
case: UIL02   screen: any part with Plasma's own controls   build: f2b92e0e   browser: BugOS 2026.12.21 (Plasma 6.8.4, KSvg 6.32, offscreen)
steps: choose the contrast theme Aquatic, Desert, Dusk or Night sky and look at a switch that is on, a slider or a progress bar of Plasma
expected: the filled part in the accent colour of the theme, and a knob that you see clearly (3:1)
actual: the filled part started in BugOS's coral in all four; the white knob on the light accent had 1.4:1 in Aquatic and Dusk and 2.2:1 in Night sky
evidence: tools/test_contrast_themes.py
fixed in: 7db98c6

## B618 [medium] [fixed] GNOME programs have white text on a light accent colour in three contrast themes, and too little contrast in dark
case: UIL02   screen: any GTK or GNOME program   build: f2b92e0e   browser: BugOS 2026.12.21 (GTK 3.24.52, GTK 4.22.5, libadwaita 1.9.4)
steps: choose the contrast theme Aquatic, Dusk or Night sky, open a GNOME program and look at a main button, a check box and a switch that is on; choose dark and look at a main button and a link
expected: text, ticks and knobs that you see clearly on the accent colour (4.5:1 for text), and that colour in the whole of a filled switch or slider
actual: white on the light accent (1.4:1 in Aquatic and Dusk, 2.2:1 in Night sky); a filled switch and slider started in BugOS's coral in all four contrast themes; in dark 4.0:1 on a main button and 3.1:1 for a link on a card, in light 4.4:1 for a link
evidence: tools/test_contrast_themes.py, tools/test_theme.sh
fixed in: 477196d 5586f5b

## B619 [high] [fixed] After another video in the same window Videos said 'Resumed at 0:30' but played from 0:00, and that became your place
case: found while fixing   screen: Videos, Continue watching   build: bea0701b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: watch a video, go back, and choose another one from Continue watching that you left at 0:30
expected: it goes on at 0:30
actual: Videos said 'Resumed at 0:30', but the film played from its beginning, and your place in it was gone; after a shorter video it said nothing and also began at 0:00
evidence: tools/test_videos.py (its check is called B556, the number of that time)
fixed in: cded210

## B620 [low] [fixed] An unexpected error in the background work of the Print window left no line in the journal
case: found while B614 was checked   screen: Print window   build: 6cf1b23c   browser: BugOS 2026.12.22 (Qt 6.11, offscreen, real CUPS in the image)
steps: let the question to CUPS end with an error of our own code
expected: the window says that printing is not available, and the journal says what went wrong and where
actual: the window said that printing is not available, and nothing said why
evidence: tools/test_print.py
fixed in: e5071db

## B621 [low] [fixed] The picture on a notification had square corners
case: CPP22   screen: notifications   build: f1b7ad9b   browser: BugOS 2026.12.21 (Qt 6.11, OpenGL and without a graphics card)
steps: get a message with the picture of who wrote it, or take a screenshot
expected: the picture has the round corners of its tile on the card
actual: a square picture lay over the round tile
evidence: tools/test_shell.py, review/cpp/repro/B621.sh
fixed in: a29d233 25c56e7

## B622 [low] [fixed] Signing out while Record what happened runs started one more recorder
case: GAM-35   screen: Captures, sign-out   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder
steps: turn Record what happened on, let it run, then sign out or stop the Captures service
expected: the recorder ends and no other one starts
actual: the service started one more recorder while it was being stopped itself
evidence: tools/test_captures.py
fixed in: 726012b 7b9429a

## B623 [low] [fixed] A clip or recording that could not be finished stayed in the Captures folder, while nothing can play it
case: GAM-36   screen: Videos, Captures folder   build: ec6c95c   browser: BugOS 2026.12.21 (Qt 6.12, offscreen), stand-in for gpu-screen-recorder; ffmpeg 8.1.3
steps: let the disk get full while a recording runs, or end the recorder by force
expected: you hear that it was not saved, and no broken file stays
actual: a file that no player opens stayed between the clips, sometimes many gigabytes large
evidence: tools/test_captures.py
fixed in: 797630b 8a59273

## B624 [low] [fixed] Your own photo in Start was a square with a circle drawn over it
case: CPP23   screen: Start, the account button   build: bd23d05d   browser: BugOS 2026.12.21 (Qt 6.11)
steps: choose a photo in Settings, Account, and open Start
expected: a round photo, as in Settings and on the sign-in and lock screens
actual: the photo was square, with a thin circle over it and a pink edge around it
evidence: tools/test_shell.py, tools/test_start_data.py, review/cpp/repro/B624.sh
fixed in: d282791

## B625 [low] [fixed] A text that reaches t() through a table, a class or an argument is in no list for translators
case: UIL13 and rev-settings   screen: Settings (sidebar, page titles and lines), Taskbar, Text editor, Bring everything from your old PC   build: 71713655   browser: BugOS 2026.12.21 (Python 3.14)
steps: python3 tools/collect-translations.py de, translate every text in de.json, start Settings with German as the language
expected: every text of the apps is in the list, or the tool says which one is not
actual: 24 of 50 names in the sidebar of Settings stay English; about 560 texts of all apps are missing from the list, and the tool says nothing about them
evidence: tools/test_edges.py
fixed in: 4f81027

## B626 [low] [fixed] Files called a copy of backup.tar.gz "backup.tar (2).gz"
case: found next to B303   screen: Files (copy, paste, Keep both, trash, Undo, Rename, Repair names), the desktop, Archives (compress), Transfer from Windows, saving several files at once   build: 56e3d72   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Select backup.tar.gz in Files. 2. Press Ctrl+C and Ctrl+V.
expected: The copy is called "backup (2).tar.gz", as in the Save window since B303.
actual: The copy was called "backup.tar (2).gz", and Archives made a folder "backup.tar (2)" from it.
evidence: tools/test_files.py "B626" (nine places, and names that have to stay as they were; fails before), also in the real image as an ordinary user
fixed in: 7171365

## B627 [medium] [fixed] Start had no apps after signing in when a recent file was on a drive that does not answer
case: QML-45   screen: Start   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open a file from a network drive or the NAS, switch that computer off, sign in and open Start
expected: Start has its apps; what is on that drive is not there for now
actual: Start stayed empty: the program that lists the apps waited in the kernel for that one file. The same for a pinned folder or file, a starter with TryExec or an icon there, a linked folder of starters and the photo of your account
evidence: tools/test_start_data.py; with a real file system that never answers: review/qml/repro/QML45.sh
fixed in: 4d5fe3f aa3a3c0

## B628 [medium] [fixed] The quick menu showed a wrong hotspot name or password when there was a ':' or a '\' in it
case: QML-46   screen: Quick menu, Mobile hotspot   build: 5b0809af   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: give the hotspot the name Jan: 5\GHz and the password Pa$$w0rd:1\2, turn it on, open the quick menu and look at the name and the password
expected: the name and the password as they are, so that a phone can connect
actual: 'Jan\: 5\\GHz' and 'Pa$w0rd\:1\\2'. Also: a wrong name for such a Wi-Fi network in the quick menu and in Welcome, and a VPN whose name ends in '\' was not in the list
evidence: tools/test_start_data.py, tools/test_quickmenu.py, tools/test_os_apps.py; review/qml/repro/QML46.sh; what the real nmcli prints: review/qml/repro/nmcli_real.sh
fixed in: c6e00ba

## B629 [medium] [fixed] One starter whose file name is not UTF-8 made Start empty
case: B479   screen: Start; quick menu   build: e26e7006   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: put a starter with a name such as caf\xe9.desktop (from an old zip or an old Linux computer) in ~/.local/share/applications, sign in and open Start
expected: Start has all other apps; KDE leaves such a starter out as well
actual: bugos-start-data stopped with an error and gave nothing: no apps, no pinned apps, no recent files. The same for a pinned folder with such a name and for such a byte in your full name. And one sound device with such a byte in its name took the whole quick menu with it
evidence: tools/test_start_data.py; in the image: review/files/repro/NEW_start_damaged_name.sh
fixed in: 01a14ca

## B630 [medium] [fixed] Files did not show a shortcut that leads nowhere, and with a drive that does not answer it called every folder empty
case: found next to B626   screen: Files (tiles, list, columns, preview, Properties, messages, copy, move, delete, trash)   build: ca76c5b   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. In a folder, make a shortcut to a file and delete that file. 2. Open the folder in Files. 3. In Home, make a shortcut to a folder on a network drive, switch that drive off, and open Home and then Documents.
expected: The broken shortcut is there with a mark of its own; you can delete, rename, copy and move it, and Properties says where it points to. What is on the drive that is off says so, and the other folders work.
actual: The shortcut was not shown; a folder with only such shortcuts said "This folder is empty". With the drive off, Home said that too, and so did every folder that you opened after it. Copying or moving a folder with such a shortcut never ended.
evidence: tools/test_files.py "B630" (17 checks: 8 fail before, 8 fail when a part of the fix is taken out, 1 guards that Qt still reads the folders without such a drive), also in the real image as an ordinary user; repro/NEW_broken_shortcut.py; repro/silent_drive.sh NEW_files_silent_drive.py REPO, with a real file system that does not answer (old code: 0 items in all three folders; now 6, 1 and 6)
fixed in: de63b30 24bc98e

## B631 [low] [fixed] Save as PDF over a shortcut replaced the shortcut, and the file that it points to stayed as it was
case: found next to B626   screen: Print window, Save as PDF (other programs, by way of the portal, and BugOS's own programs)   build: ca76c5b   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Make a shortcut in Documents to "Report.pdf" in another folder. 2. Print something, choose Save as PDF, pick that shortcut and confirm Replace.
expected: The file that the shortcut points to is the new PDF, and the shortcut is still one, as in the Text editor and the PDF reader.
actual: The new PDF stood in Documents in the place of the shortcut, and the file that it pointed to was still the old one. All three ways did that: the whole document, some pages, and BugOS's own programs.
evidence: tools/test_print.py "B631" (3 checks, fail before), also in the real image as an ordinary user; repro/NEW_print_over_shortcut.py; repro/NEW_save_over_shortcut.py (all programs that save)
fixed in: ef02c14

## B632 [low] [fixed] In English, BugOS Switch puts files with Dutch names in Documents and Pictures

case: E-SWITCH-names   screen: the window that brings your files over from Windows   build: 0a48864f   browser: -
steps: bring the bookmarks and the wallpaper of Windows over, with BugOS in English.
expected: names in the language of BugOS.
actual: "Bladwijzers-van-Windows.html" and "Windows-achtergrond.jpg".
evidence: tools/test_backup.py.
fixed in: 0bc6d5d

## B633 [low] [fixed] "Undo everything" names settings by their name in the log

case: E-SWITCH-undo   screen: the window that brings your files over from Windows   build: 0a48864f   browser: -
steps: choose "Undo everything" when a setting cannot go back.
expected: the name that the setting has in Settings, in the language of BugOS.
actual: "Not everything could go back (donker, tijdzone)", also in English.
evidence: tools/test_switch_slimmer.py.
fixed in: ca76c5b

## B634 [low] [fixed] A transfer from Windows that stopped halfway keeps the title "Transferring…"

case: E-SWITCH-stopped   screen: the window that brings your files over from Windows   build: 0a48864f   browser: -
steps: let the disk of the computer get full during the transfer, or pull the drive out.
expected: the window says that the transfer stopped and what you can do.
actual: the big title stayed "Transferring…", with "Leave this window open" and a progress bar, while nothing went on any more. Only a line of small text said what was wrong.
evidence: tools/test_switch_slimmer.py.
fixed in: 5899574

## B635 [medium] [fixed] An upright photo from a phone lay on its side as your account photo
case: CPP23   screen: Settings, Account; Start; the sign-in and lock screens   build: 01a14caf   browser: BugOS 2026.12.21 (Qt 6.11)
steps: Settings, Account, Choose a photo, and pick a photo that a phone took upright
expected: the photo stands upright, as in Photos and Files
actual: it lay on its side everywhere; a photo of 108 or 200 megapixels was refused
evidence: tools/test_native_account.py
fixed in: 9cbffba a58fffa

## B636 [medium] [fixed] Music and Videos could freeze for good the first time that a sound stopped
case: found while fixing   screen: Music and Videos, Stop, the end of the queue, or closing the window   build: bea0701b   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: play a song or a film, and stop it or close the window
expected: the sound stops, and the window works or closes
actual: about once in 50 to 150 times, and more often on a busy computer, the window stood still for good, because it and the sound thread of Qt waited for each other
evidence: tools/test_muziek.py, tools/test_edges.py; review/media/repro/B636.py
fixed in: 4e4b135

## B637 [high] [fixed] A small picture could keep the processor busy, fill the memory or stop a window for good

case: E-HOSTILE   screen: Files, the Open window, Photos, Music, Settings, the Store, Task Manager, Quarantine, "App stopped"   build: 0a48864f   browser: Qt 6.11.3, KWin 6.8.4
steps: 1. Put an SVG of 2 kB with a thousand million shapes in a folder and open that folder in Files. 2. Install an app whose icon is such a file and open Settings > Apps.
expected: that one picture keeps its ordinary icon, and everything else works on.
actual: 1. A processor was busy for good, no file got a preview any more, and Files never ended after you closed it. 2. Settings, the Store, Task Manager, Open with and "App stopped" stood still for good. Other kinds asked for all memory (a PNG of 770 kB: 2.3 GB).
evidence: tools/test_pictures.py (it also fails when a program reads a picture from outside in another way), tools/hostile_pictures.py, and the real programs in the real KWin before and after.
fixed in: 3fb6e8d 3f94e9c d752b35

## B638 [high] [fixed] A small picture from an app could stop the whole desktop

case: CPP24   screen: notifications, the tray, menus, the desktop, the sign-in screen   build: 9a699736   browser: Qt 6.11, KWin 6.8.4
steps: run notify-send --icon=/tmp/app.svg Anna Hi, with an SVG of 2 kB that refers to itself nine deep; or a JPEG XL of 10 kB with a hundred layers.
expected: the message comes, without that picture, and the desktop works on.
actual: no taskbar, no Start and no notification any more; as a photo it stopped all other photos, and on the sign-in screen the wallpaper.
evidence: shell/test/meldingen_test.cpp, tools/test_shell_dbus.sh, tools/test_sddm_thema.py, tools/test_lockscreen.py.
fixed in: 35d7a04 ffceb20 c620999 b8cbb48 36293c6

## B639 [high] [fixed] Website: the slider for light and dark has no label that you can see

case: F01-A3   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: scroll to "You choose." and look at what the slider is for; the plain check of forge does the same.
expected: a field has a label that everybody sees, and a screen reader says the same words.
actual: only a screen reader was told what it is for.
evidence: plaincheck.py: 1 finding of the kind "high" before, 0 after; e2e/f01-website.spec.ts F01-A3.
fixed in: b454bbe

## B640 [low] [fixed] GTK programs can have KDE's blue on a new account until the next sign-in or change of theme
case: UIL02   screen: any GTK program after the first sign-in   build: 71713655   browser: BugOS 2026.12.21 (kded 6, kde-gtk-config of Plasma 6.7)
steps: make a new account and sign in on a computer that is busy at that moment, then open a GTK program
expected: BugOS's red, as everywhere else
actual: KDE's blue: ~/.config/gtk-3.0 and gtk-4.0 have no colors.css, because KDE writes it only into a folder that is there and it was earlier than the folder; the journal has "gtk.css: No such file or directory" twice
evidence: tools/test_theme.sh
fixed in: 4303531

## B641 [low] [fixed] Settings, Keyboard: the hint in the field to try the keys is cut off

case: E-HINTS   screen: Settings, Keyboard   build: 0a48864f   browser: -
steps: open Settings > Keyboard, in English or in Dutch.
expected: "Hold down a key here" fits in its field.
actual: the field had room for 124 px; the English text needs 133 px and the Dutch one 183.
evidence: tools/test_native_layout.py looks at the hint of every empty field of every app now.
fixed in: 9be3e98

## B642 [low] [fixed] The names of startup apps, keyboards and time zones exist only in Dutch and English
case: UIL13   screen: Settings > Time and language, Settings > Startup apps, Task Manager > Startup apps   build: 71713655   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: put a de.json with "Belgian (AZERTY)", "Athens" and "KDE Connect (link your phone)" in the translations folder and start Settings with German as the language
expected: the three names in German, and every such name in the list for translators
actual: they stay English, and none of them is in template.json: the code chooses between Dutch and English itself
evidence: tools/test_edges.py
fixed in: 356e2a2

## B643 [medium] [fixed] In the player of Videos you could not see where the keyboard was on nine buttons, and Tab did nothing when the buttons were gone
case: found while fixing   screen: Videos, a film that is open   build: 4e4b1351   browser: BugOS source (Qt 6.12, offscreen)
steps: open a film and go along its buttons with Tab; do it again while the film plays and the buttons are gone
expected: the button with the keyboard on it has a ring, and Tab brings the buttons back
actual: From the start, Next, 10 seconds back and forward, CC, the speed, Back to your videos and Open another video did not change at all, Mute only became smaller, and the film itself was a stop without a sign; with the buttons gone Tab did nothing, so without a mouse you had to pause first to get to CC, the speed or More
evidence: tools/test_accessible_names.py, tools/test_videos.py
fixed in: e239285

## B644 [high] [fixed] Website: visitors take the example of BugOS Switch for a check of their own computer

case: F01-W1 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: let two people who are new to computers read the page from pictures, with the question "can my computer run it?".
expected: they see that the window on the page is a picture of an example.
actual: both took the green ticks ("16 GB. Plenty.") for a check of their own computer, and one wanted to press Next, a button that did nothing.
evidence: the plain walk; e2e/plain.spec.ts F01-W1.
fixed in: 732c1dc

## B645 [high] [fixed] Website: the steps from Windows to BugOS stop at a filled USB stick

case: F01-W2 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: let the same two people answer "what do I do now?" after the last step.
expected: the steps go on until BugOS is installed.
actual: neither could: nothing said that you start the computer from the stick (F12, F11, F9 or Esc), that you can look around first, and how you install.
evidence: the plain walk; e2e/plain.spec.ts F01-W2.
fixed in: 6242e85

## B646 [high] [fixed] Website: nothing says what happens to Windows and to your files, or how to go back

case: F01-W3 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: look for what "in place of Windows" does to the disk, and for the way back.
expected: the page says that it removes Windows and everything on that disk, before you do it.
actual: nothing on the page said it, and "Undo everything puts it back the way it was" sounded as if Windows comes back.
evidence: the plain walk; e2e/plain.spec.ts F01-W3.
fixed in: 91ab211

## B647 [medium] [fixed] Website: "still in development" stands below the first download button, without a way out for one computer

case: F01-W4 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: go from the top of the page to the first download.
expected: the warning comes before the download, with something that a person with one computer can do.
actual: it was the last thing on the page, and asked for "a spare computer or a virtual machine".
evidence: the plain walk; e2e/plain.spec.ts F01-W4.
fixed in: d30bc1a

## B648 [medium] [fixed] Website: the first screen does not say what BugOS is

case: F01-W5 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: read the first screen and say what BugOS is, and for whom.
expected: a newcomer knows that it goes on the computer that they have, in place of Windows or next to it.
actual: "An operating system … made for Bugie": Bugie is explained nowhere, and one of the two thought that BugOS is a computer you buy.
evidence: the plain walk; e2e/plain.spec.ts F01-W5.
fixed in: 759cbaa

## B649 [medium] [fixed] Website: three downloads next to each other, and nothing says which one to take

case: F01-W6 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: go to Download and choose.
expected: one download says that it is all you need, and the others say what they are for.
actual: the two .iso files had the logo and the name BugOS, so they looked like the thing to pick, while BugOS Switch next to them does it all.
evidence: the plain walk; e2e/plain.spec.ts F01-W6.
fixed in: bc02030

## B650 [medium] [fixed] Website: a picture of a window looks like a message of your own computer

case: F01-W7 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: scroll past "Photo Editor stopped working", the print window with "Bugie's HP LaserJet" and the Welcome window.
expected: a line says that it is an example.
actual: they stood there without a word, with buttons that looked real.
evidence: the plain walk; e2e/plain.spec.ts F01-W7.
fixed in: c6fc0ed

## B651 [medium] [fixed] Website: the picture of the USB stick shows another stick than the one you download

case: F01-W, pictures (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium
steps: compare the picture of the stick's window with the stick that the page lets you make.
expected: the same stick, which takes BugOS from the internet.
actual: "No internet? No problem: BugOS installs from the stick": that is the stick that has BugOS on it.
evidence: tools/test_native_installer.py checks the scene.
fixed in: afe1095

## B652 [low] [fixed] Website: small words that visitors stumble over

case: F01-W9 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium
steps: read the page as somebody who has one computer.
expected: words that are true for that computer.
actual: "Passwords never do", files "from your old computer" (it is the same computer), updates "last night" while the computer was off, and no reason why a bigger USB stick is useful.
evidence: e2e/plain.spec.ts F01-W9.
fixed in: 4b56706

## B653 [low] [fixed] Website: letters of the big headings run into each other

case: F01-W8 (the plain walk)   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium, 390 and 1440 px wide
steps: look at "Everything", "computer" and "werkt" in the headings.
expected: every letter stands by itself.
actual: the spacing was so tight that letters touched.
evidence: e2e/plain.spec.ts F01-W8 paints every pair of letters with the page's own spacing and counts the shapes.
fixed in: 7f60e19

## B654 [low] [fixed] Once the mouse had left the film, the buttons on it went away after 0.6 seconds instead of 2.5
case: found while fixing   screen: Videos, a film that plays   build: 4e4b1351   browser: BugOS source (Qt 6.12, offscreen)
steps: play a film, move the mouse out of the window and back, and stop moving it over the film
expected: the buttons stay 2.5 seconds
actual: they were gone after 0.6 seconds, at every move and in every next film, until you closed Videos
evidence: tools/test_videos.py
fixed in: d922bd8

## B655 [medium] [fixed] Website: it names a file to double-click that does not exist

case: F01-W10   screen: S01-home, S02-home-nl   build: 0a48864f   browser: Chromium
steps: download BugOS Switch and do what the page says: unzip it and double-click "BugOS Switch".
expected: the file has that name.
actual: there is "BugOS-Switch", the text of the program, which Windows opens in Notepad, and "Start BugOS Switch", which starts it. The card at the bottom of the page had no instruction at all.
evidence: e2e/plain.spec.ts F01-W10 looks for the name among the files that go into the zip file.
fixed in: e94367b

## B656 [medium] [fixed] Classic desktop: the snip was gone from the clipboard after the Snipping tool ended
case: DIS23   screen: Snipping tool, classic desktop   build: 9a699736   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4, Klipper)
steps: sign in to the classic desktop, copy a text, press Print Screen and choose Everything; paste after the tool ended (an hour later)
expected: the picture, as in the BugOS desktop since B472
actual: the text that you copied before the picture
evidence: tools/test_knip.py, repro/KNIP_CLIPBOARD.py
fixed in: 00a7fe5

## B657 [low] [fixed] The Snipping tool made the PNG of every snip twice
case: DIS24   screen: Snipping tool, editor   build: 9a699736   browser: BugOS 2026.12.21 (Qt 6.11, KWin 6.8.4)
steps: open a snip of a 4K screen in the editor and draw a line
expected: the picture is made once, for the file and for the clipboard
actual: made again for the BugOS shell, which reads every copy since B472: the editor stood still for 0.4 s two times after each stroke
evidence: tools/test_knip.py, repro/clip/stroke.py
fixed in: 43776ec

## B658 [low] [fixed] With Large text round buttons were squares: Play in Music, the colours of the Snipping tool, and more
case: found while fixing   screen: Music, the PDF reader, the Snipping tool and Archives, with Large text on   build: 4e4b1351   browser: BugOS source (Qt 6.12, offscreen)
steps: turn on Large text in Settings, and open Music, a document in the PDF reader, a picture in the Snipping tool, and Archives
expected: the same round shapes as at the normal size, only larger
actual: the big Play button of Music was a black square, and so were the colours of the Snipping tool that were not chosen and the circle on the first page of Archives; the bar with the page and the zoom in the PDF reader had square ends
evidence: tools/test_edges.py, tools/test_muziek.py
fixed in: 684836f

## B659 [low] [fixed] Scrolling over a tray icon does nothing for some apps

case: E-TRAY-wheel   screen: taskbar, tray icon of a music player   build: 0a48864f   browser: bugos-shell
steps: scroll over the tray icon of an app that changes its volume that way.
expected: the volume changes, as in KDE.
actual: nothing: KDE sends 120 for each notch of the wheel and such an app divides by it, but BugOS sent 1.
evidence: shell/test/systeemvak_test.cpp.
fixed in: e691b4a

## B661 [medium] [fixed] Website and README: the pictures show the design from before December 2026

case: F01-PICTURES   screen: S01-home, S02-home-nl, README.md   build: 0a48864f   browser: Chromium
steps: compare the desktop, Start and the quick menu on the page with BugOS itself.
expected: BugOS as you get it.
actual: Start with a greeting, other corners and another taskbar: the scripts that make the pictures no longer fitted the desktop. The picture of Welcome was stretched by a tenth.
evidence: tools/test_screenshots.py makes all of them in CI now, and tools/website/build.py stops when a picture has another size than the page says.
fixed in: 41cc555 0e0ac49 0969630

## B662 [low] [fixed] "All apps" in Start is not in the middle of its button

case: E-START-button   screen: Start   build: 0a48864f   browser: bugos-shell
steps: open Start and look at the button next to "Pinned".
expected: the words in the middle, in a button with round ends, like every button with a word on it.
actual: 10 px of room on the left and 21 px on the right, with corners of 8 px.
evidence: tools/test_menus.py.
fixed in: 75a3dd2

## B663 [medium] [fixed] The window of Videos froze for good when a network drive did not answer
case: found while fixing   screen: Videos, with films on a network drive   build: 9dd0f0c7   browser: BugOS source (Qt 6.12, offscreen)
steps: have a film from a network drive in the playlist, turn that drive off, and open Videos; or with the drive off open, drop or choose a film from it, go to the next one, choose subtitles, go back to the overview, or close the window
expected: the window keeps working and says that the videos cannot be reached, and the film opens when the drive answers after all
actual: in 16 of the 17 cases that were measured the window stood still for good; one film from such a drive in the playlist was enough to get no window at all
evidence: tools/test_videos.py; review/media/repro/B663.py
fixed in: 3a23e02

## B664 [low] [fixed] In the playlist next to the picture in Videos you could only choose with the mouse
case: found while fixing   screen: Videos, a film that is open, with the playlist (P)   build: 9dd0f0c7   browser: BugOS source (Qt 6.12, offscreen)
steps: open a film, press P, and go to another film in the list with Tab and the arrow keys
expected: P brings you into the list, the arrow keys go along the films and Enter plays one
actual: Tab went past the list and the arrow keys changed the volume, so without a mouse, or with a screen reader, you could not choose a film there; and a double click opened the film twice
evidence: tools/test_videos.py, tools/test_accessible_names.py
fixed in: a326b80

## B665 [low] [fixed] A copied picture could not be pasted in a Windows program after its own program had closed
case: CPP25   screen: Windows programs, Paste   build: 9a699736   browser: BugOS 2026.12.21 (KWin 6.8.4, Xwayland, Wine 11)
steps: copy a picture in Photos, close Photos, and paste in a Windows program
expected: the picture is pasted, as in the classic desktop
actual: nothing: the Windows program saw no picture on the clipboard
evidence: shell/test/clipboard_test.cpp, review/cpp/repro/B665.sh
fixed in: 4de1a79

## B666 [low] [fixed] Files: the zoom buttons are cut off and too low

case: E-FILES-zoom   screen: Files, the bar at the bottom   build: 0a48864f   browser: -
steps: look at the minus and the plus next to the zoom slider.
expected: whole buttons, at the height of the slider.
actual: they were 32 px high in a bar of 25 px: cut off, with the icons 3 px too low.
evidence: tools/test_files.py.
fixed in: 6afaa70

## B667 [medium] [fixed] Music and Videos froze when the drive stopped answering while something played from it
case: found while fixing   screen: Music and Videos, with songs and films on a network drive   build: 9dd0f0c7   browser: BugOS source (Qt 6.12, offscreen)
steps: play a song or a film from a network drive, turn that drive off, and choose the next song, the radio or another film, or close the window
expected: the next one plays, and the window closes and can be opened again
actual: the window froze for good; after closing it the program stayed behind until the drive answered, and a new start had to wait for that
evidence: tools/test_muziek.py, tools/test_videos.py, tools/test_edges.py; review/media/repro/PLAYING.py
fixed in: b0c5c0f

## B668 [low] [fixed] Task Manager: a full drive shows a Storage ring of 95 percent

case: E-TASKS-storage   screen: Task Manager, Overview   build: 0a48864f   browser: -
steps: fill the drive until there is no room left for you, and look at the ring next to "0 GB free".
expected: a ring that is full.
actual: 95 percent: it left out the part that the drive keeps for the system. Files does count it.
evidence: tools/test_task_manager.py: 0.90 before, 1.00 after on the same numbers.
fixed in: fc9c3bb

## B669 [medium] [fixed] In half a laptop screen the Store cuts its Install buttons off and Settings slides sideways

case: E-HALF   screen: Store, Settings   build: 0a48864f   browser: -
steps: on a laptop screen of 1280 px press Win+Left with the Store or Settings open; once more with Large text.
expected: everything is on the screen, as in Windows and macOS.
actual: the sidebar kept its 248 px (298 with Large text) of the 640: 58 px of the Install buttons was gone (204 px in Dutch with Large text), and with Large text nearly every page of Settings slid sideways.
evidence: tools/test_native_layout.py, tools/test_accessible_names.py; pictures at 640 px with letters of 1.0, 1.2 and 1.5.
fixed in: f6ae599

## B670 [low] [fixed] Music did not fit in half of a laptop screen
case: found while fixing   screen: Music, in half of the screen   build: e0025a83   browser: BugOS 2026.12.21 (Qt 6.11, KWin)
steps: open Music on a screen of 1280 or 1366 px and press Win+Left; do it in English and in Dutch, and with Large text
expected: everything in the window can be seen and used, as in the other programs
actual: buttons and the search field of Radio were cut off, on five of the nine pages in English and on all but Artists in Dutch with Large text; lists slid sideways, and there was hardly room for the name of the song
evidence: tools/test_muziek.py, tools/test_accessible_names.py
fixed in: e57ed4a 0f98ae5

## B671 [medium] [fixed] In half a laptop screen a button of Backup is cut off

case: E-HALF   screen: Backup   build: 0a48864f   browser: -
steps: press Win+Left on a screen of 1280 px with Backup open, in Dutch, or in English with Large text.
expected: the whole text of every button.
actual: "Eén bestand of map terugzetten" had 233 of the 257 px that it needs (195 of 303 with Large text), and "Restore one file or folder" 238 of 247.
evidence: tools/test_native_layout.py looks at seven apps in half a screen, with three sizes of letters, in both languages.
fixed in: 0b6cdca

## B672 [low] [fixed] A point in Dutch: 1.5 GB, 0.5%

case: E-NUMBERS   screen: Nearby share, Quarantine, the progress of an update, Task Manager's details   build: 0a48864f   browser: Qt 6.11.3
steps: choose Dutch and receive a file with Nearby share, or look at the details of a process.
expected: a comma, as in the other programs. A language that a translation adds has its own sign.
actual: a point there, and in every other language than Dutch and English a point everywhere. Videos only knew Dutch and English subtitles as your own language.
evidence: tools/test_os_apps.py, tools/test_edges.py.
fixed in: f7d4235 7b177d7

## B673 [medium] [fixed] Task Manager does not fit in half a laptop screen

case: E-HALF   screen: Task Manager, every page   build: 0a48864f   browser: -
steps: press Win+Left on a screen of 1280 px with Task Manager open, with normal letters and with Large text.
expected: every list and card is on the screen.
actual: Details slid 18 px out of the window (122 with Large text), Performance 78 px, Services 61 px; of App history you saw 48 px of the names; with Large text the tabs at the top were cut off.
evidence: tools/test_native_layout.py, tools/test_task_manager.py, tools/test_titlebar.py: all fail on the code before.
fixed in: 4333290

## B674 [low] [fixed] In a narrow window with Large text a button next to a long text is cut off

case: E-HALF   screen: Settings > Sign-in options; Files with damaged file names   build: 0a48864f   browser: -
steps: make the window of Settings 768 px wide with Large text, in Dutch; open a folder with a damaged name in Files at 640 px.
expected: the button goes under the text when there is no room next to it.
actual: "Wachtwoord wijzigen…" had 219 of 238 px and "Namen herstellen" 168 of 170 (122 of 204 with the largest letters).
evidence: tools/test_native_layout.py.
fixed in: 57cc115

## B675 [low] [fixed] A button, a field or a list that is off looks almost the same as one that is on
case: UIL15   screen: every app: Text editor > Find, Print > Pages, Open and Save > Save, Settings > Contrast themes   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Print with no printer, or the password window with an empty field, in the light, the dark and a contrast theme, and look at what you cannot use now
expected: what is off is grey in every theme, and you see at once that you cannot press it
actual: of 33 kinds of controls most kept the colours of "on": fields, lists, chosen cards, quiet buttons and icons looked the same, and in the contrast themes even the outline did
evidence: tools/test_contrast_themes.py
fixed in: 313ce99

## B676 [medium] [fixed] Drop-down lists have no arrow: they look like a text field
case: UIL15   screen: Print, Text editor > Font, Open and Save > File type, a PDF form, Quarantine   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Print and look at Paper, Orientation and Colour
expected: a small arrow at the right side, as every list of a desktop has
actual: no arrow, so you do not see that you can choose; only the password window had one. A value that is too long was cut off in the middle of a letter
evidence: tools/test_contrast_themes.py
fixed in: ca7abbf

## B677 [low] [fixed] In the contrast themes you hardly see which part of a choice is chosen
case: UIL15   screen: every choice of two or more parts, for example Glass and Solid (Settings > Taskbar), Standard and Scientific (Calculator)   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: choose the contrast theme Night sky or Desert and look at such a choice
expected: the chosen part stands out as clearly as a chosen row, and the choice has an outline like every other control
actual: the surface of the chosen part was only 1.1 to 1.4 times lighter or darker than the rest, and there was no outline
evidence: tools/test_contrast_themes.py
fixed in: 5e5e335

## B678 [low] [fixed] Task Manager, Performance: with a quiet network every tile is cut off on the right

case: E-TASKS-tiles   screen: Task Manager, Performance   build: 0a48864f   browser: -
steps: open Performance while nothing uses the network.
expected: the tiles fit in their column.
actual: "↓ 512 bytes/s  ↑ 512 bytes/s" made the network tile 252 px wide in a column of 232 px, and the widest tile sets the width of all of them.
evidence: tools/test_task_manager.py: seven speeds.
fixed in: 7e16ca9

## B679 [high] [fixed] The desktop stands still for good with a shortcut to a network drive that is off

case: E-SILENT-desktop   screen: the desktop, the taskbar, notifications, the wallpaper   build: 0a48864f   browser: Qt 6.11.3, KWin 6.8.4
steps: 1. Put a shortcut to a folder on a network drive on the desktop. 2. Turn that drive off and sign in. 3. Let a download arrive on the desktop.
expected: the shortcut says that its drive does not respond, and everything else works on.
actual: no icon showed, and after the download there was no taskbar, no Start and no notification any more. The wallpaper, a pinned app, the picture of a notification and an icon in the tray on such a drive did the same.
evidence: shell/test/desktopfiles_test.cpp, meldingen_test.cpp, systeemvak_test.cpp and instellingen_test.cpp with shell/test/silentdrive.cpp as the drive; tools/test_shell.py, tools/test_shell_dbus.sh, tools/test_start_data.py.
fixed in: e997828 ab9e64b ebd0b21

## B680 [high] [fixed] The Open and Save window never came with its last folder on a network drive that is off, and the other apps got no window either
case: found next to B630   screen: Open and Save window (apps from the Store, by way of the portal, and BugOS's own programs)   build: f6ae599   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. In an app from the Store, open a file from a folder on a network drive. 2. Switch that drive off. 3. Choose Open in that app again, and then in another app.
expected: Both windows come at once. The first one opens in another folder and says that the drive is not responding; it goes there after all when the drive wakes up.
actual: Neither app got a window. Measured with a drive that really does not answer: no window in 8 seconds for app A, nor for app B, which has nothing on that drive; both came when the drive was back. The same with a folder that the app itself sends. A shortcut, a place in the sidebar or a typed name on such a drive stopped an open window, and a program that had shown a picture from there never ended.
evidence: tools/test_kiezer.py "B680" (6 checks; the first fails before, the others fail when a part of the fix is taken out), also in the real image as an ordinary user; repro/silent_drive.sh NEW_open_window_other_apps_wait.py REPO, with the real service and a real file system that does not answer (now 0.2 s for app A and 0.1 s for app B); repro/silent_drive.sh NEW_open_window_preview_end.py REPO
fixed in: 9d840e8

## B681 [medium] [fixed] The Open and Save window did not show a shortcut that leads nowhere, and with one to a drive that is off it called every folder empty
case: found next to B630   screen: Open and Save window (tiles, list, messages)   build: c895cce   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. In Home, make a shortcut to a file and delete that file. 2. In any program choose Open and look in Home. 3. Make a shortcut in Home to a folder on a network drive, switch that drive off, and choose Open again; look in Home and then in Documents.
expected: The broken shortcut is there with the mark of Files, and choosing it says why it leads nowhere. The shortcut to the drive that is off says "not responding", and the other folders work.
actual: The broken shortcut was not shown. With the drive off, Home said "This folder is empty", and so did every folder that you opened after it. Opening the shortcut to the drive stopped the window.
evidence: tools/test_kiezer.py "B681" (7 checks, all fail before), also in the real image as an ordinary user; repro/silent_drive.sh NEW_open_window_silent_drive.py REPO, with a real file system that does not answer (old: three empty folders; now everything, and no wait longer than 0.16 s)
fixed in: bf54e91

## B682 [low] [fixed] Saving a playlist or a report over a shortcut replaced the shortcut, and the file that it points to stayed as it was
case: found next to B631   screen: Music (Save as file) and Settings, Troubleshooting (Save report)   build: c895cce   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Make a shortcut to a playlist file in another folder. 2. In Music, open a playlist, choose Save as file and choose the shortcut. 3. Open the file in the other folder.
expected: The file in the other folder has the new list, and the shortcut is still a shortcut.
actual: The shortcut had become an ordinary file and the file in the other folder still had the old list. The same with Save report in Settings. Both said that it was saved.
evidence: tools/test_muziek.py "B682" and tools/test_report.py "B682" (both fail before), also in the real image as an ordinary user; repro/NEW_save_over_shortcut.py REPO, with every program that saves
fixed in: 88bad47

## B683 [low] [fixed] The list view of Files had a red frame around the first row though nothing was chosen, and Music around the first song
case: found next to B630   screen: Files (list view) and Music (Songs, an album, a playlist)   build: c895cce   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Open Files and choose the list view. 2. Open a folder with a double click and go back with the arrow at the top. 3. Click a file. 4. Open Music, Songs, and click a song.
expected: No red without the keyboard. What you click is grey. With Tab the ring is around the row that you are on, as in the tiles.
actual: The first row of the folder had a square red frame with a red tint, though nothing was chosen, and so had every row that you clicked. In Music the same with the first song and the song that you clicked.
evidence: tools/test_files.py "B683", tools/test_muziek.py "B683" and tools/test_design_rules.py "own frame" (all fail before); repro/NEW_ring_in_views.py and repro/NEW_music_focus_frame.py; pictures in dark and light
fixed in: 4e441d4

## B684 [high] [fixed] The Text editor never opens again when a file of the last time is on a network drive that is off

case: E-SILENT-editor   screen: Text editor   build: 0a48864f   browser: Qt 6.11.3
steps: 1. Open a file on a network drive in the Text editor and close the window. 2. Turn the drive off. 3. Open the Text editor.
expected: the window opens, with your other files, and says about this one that its drive does not respond.
actual: there was never a window. With the file already open, the window stood still for good at the next look for changes, with the text that you had not saved.
evidence: tools/test_teksteditor.py with tools/fake_silent_drive.py.
fixed in: 2bb9275 3975a83 d9b4dcb

## B685 [low] [fixed] Website: at 320 px with wide letters the Dutch page slides sideways

case: F01-X9   screen: S02-home-nl   build: the branch after B652   browser: Chromium, 320 px wide
steps: open /nl.html at 320 px (also a laptop at 400 percent zoom) with the letter spacing that a reader with dyslexia can set (WCAG 1.4.12).
expected: only up and down.
actual: the table with what your computer needs was 304 px wide in a column of 280, so the page was 4 px wider than the screen.
evidence: e2e/level5.spec.ts F01-X9.
fixed in: aaeb223

## B686 [low] [fixed] With two screens, what you type goes nowhere after you close the last window on one of them

case: E-SCREENS   screen: the desktop with two screens   build: published image 2026.12.21   browser: KWin 6.8.4 with two virtual screens
steps: work in a window on one screen, open the Calculator on the other one, close it, and type.
expected: the window that you worked in has the keyboard again, as in Windows.
actual: no window had it, until you clicked in one. Alt+F4 asked to shut down.
evidence: with the real KWin: "nothing has the keyboard" before, the window you used last after; tools/test_kwin_bugos.py checks the setting.
fixed in: 68ec892

## B687 [low] [fixed] A quiet button has grey words next to a black icon

case: E-QUIET   screen: every program: Remove, Add a printer, Check again, Cloud backup   build: 0a48864f   browser: Qt 6.11.3
steps: look at Add a printer on the page Printers, or at Cloud backup in Backup.
expected: icon and words in one colour, lined up with the text above them.
actual: grey words, a black icon, and in Backup the button began 18 px further to the right than the text.
evidence: tools/test_contrast_themes.py (Q).
fixed in: 651a9c8

## B688 [low] [fixed] The same file has another size in every program

case: E-SIZES   screen: Photos, the PDF reader, Archives, Quarantine, Backup, downloads, the Store   build: 0a48864f   browser: Qt 6.11.3
steps: look at the size of one photo in Files, in Photos and in Archives.
expected: the same number.
actual: 40 kB, 38.9 KB and 40.0 KB: some counted in units of 1024, some in units of 1000, each with a function of its own.
evidence: tools/test_os_apps.py, tools/test_edges.py.
fixed in: f7d4235

## B689 [medium] [fixed] A screen reader says only the value of a drop-down list, not what the list is for
case: UIL14   screen: Quarantine (which one, what to show), Font, Open and Save > File type and Encoding, the password window, a PDF form   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11 and 6.12, offscreen)
steps: turn on the screen reader, open Text editor > Font and go to Size with Tab
expected: "Size, 12"
actual: only "12". On Linux Qt does not pass on the name that a program gives a drop-down list, only a label that belongs to it
evidence: tools/test_accessible_names.py, tools/test_accessibility.py
fixed in: 5fb0874

## B690 [low] [fixed] Settings names the standard keys of a shortcut that you gave other keys

case: E-SETTINGS-keys   screen: Settings, Sign-in options and Accessibility   build: published image 2026.12.21   browser: -
steps: give "Lock the screen" other keys on Keyboard > Keyboard shortcuts, and look at Sign-in options (the same for the screen reader, zoom and Invert colours on Accessibility).
expected: the keys that work now.
actual: "Windows key + L", "Windows key + Ctrl + Enter", "Windows key and + or −" and "Windows key + Ctrl + I", also when these did nothing any more.
evidence: tools/test_shortcuts.py, the three B690 lines.
fixed in: 3601ff9

## B691 [medium] [fixed] In the contrast themes a menu does not show which entry you are on
case: UIL02   screen: every menu: in BugOS's apps, of the taskbar, Start (its search results too), Win + X, the tray and the desktop, and in KDE's programs   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11, Kvantum 1.1.6, offscreen)
steps: choose a contrast theme, open a menu and go down with the arrow keys
expected: you see on which entry you are before you press Enter
actual: nothing changed on the screen: the soft surface of the entry has the colour of the page in those themes
evidence: tools/test_contrast_themes.py, tools/test_shell.py, tools/qml-test.py
fixed in: 40b0ff0

## B692 [medium] [fixed] An open drop-down list hardly shows which row you are on
case: UIL02   screen: Print, Text editor > Font, Open and Save, the password window, a PDF form   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: open Paper in Print and go down with the arrow keys
expected: the row that you are on stands out as in a menu
actual: only a thin line around the row, 2.6:1 in light, 1.0:1 in dark and in true black, and nothing at all in Night sky
evidence: tools/test_contrast_themes.py
fixed in: 40b0ff0

## B693 [low] [fixed] The example text in an empty field is too faint
case: UIL02   screen: Print > Pages, Save > File name, Settings > Wi-Fi > password, every search field   build: 17448b7e   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: look at an empty field with an example in it, in light and in the contrast theme Desert
expected: 4.5:1 as for every other quiet text, and 7:1 in a contrast theme
actual: 3.4:1 in light, 2.6:1 in Desert, and 1.7:1 when the field is off
evidence: tools/test_contrast_themes.py
fixed in: 9c8ddb3

## B694 [high] [fixed] An icon that an app brings along could stop the desktop for good

case: E-HOSTILE-icon   screen: Start, the taskbar and its previews, the tray, notifications, the desktop   build: 0a48864f   browser: KWin 6.8.4, the icon loader of KDE
steps: 1. Install an app (a Flatpak without any permission) whose icon is an SVG of 2 kB with a thousand million shapes. 2. Open Start, or pin the app.
expected: the app has the icon of any other program, and everything works on.
actual: the taskbar, Start and the notifications stood still for good; with the app pinned also after every new sign-in. A name of 2 kB full of dashes cost half a minute.
evidence: shell/test/themeicons_test.cpp, shell/test/instellingen_test.cpp, and 13 places in the real KWin with an ordinary and a hostile icon: 11 failed before, none now. What stays is in security.md: KWin itself reads the icon of an app with KDE's own code.
fixed in: 8db2f78

## B695 [low] [fixed] After a menu, a drop-down list or a dialog you could not see where the keyboard was
case: found while fixing   screen: every BugOS program   build: e0025a83   browser: BugOS 2026.12.21 (Qt 6.11, KWin)
steps: go with Tab to a button that opens a menu, open it with the space bar and close it with Esc; do the same with a drop-down list and with a dialog
expected: the ring is around the same button or list again
actual: the keyboard was there again, but the ring was gone until you pressed Tab once more; so it was in all nine ways that were tried, and after another window had been in front
evidence: tools/test_native_layout.py
fixed in: bc10732

## B696 [medium] [fixed] With a contrast theme you hardly see which row of a list or a sidebar is chosen
case: UIL02   screen: every app with a list or a sidebar (Settings, Files, Task Manager, Music, Videos, PDF reader, Text Editor, Archives, Quarantine)   build: 4e441d47   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: turn on a contrast theme (Settings > Easier to see), open Files and click on a file, or look which page of Settings is open
expected: the chosen row has the theme's selection colours, as in Windows
actual: its surface is 1.0 to 1.3:1 with the rows around it, and the ring of the keyboard hardly shows on it
evidence: tools/test_contrast_themes.py
fixed in: ebaab77

## B697 [low] [fixed] A link of a Windows program that you removed still opens Windows

case: E-WINDOWS-links   screen: Files > Programs, Uninstall   build: published image 2026.12.21   browser: -
steps: install a Windows program that opens its own links (discord:, spotify:), remove it, and click such a link in a web page.
expected: the app that you have for it now, or the question which app to use.
actual: until the next start of a Windows program the starter that Wine made for the link was still there: it started Wine, and nothing came.
evidence: with the real Wine 11: wine-protocol-bugtool.desktop was still there after the program had gone; tools/test_wine_install.py, the two B697 lines.
fixed in: e0025a8

## B698 [low] [fixed] A page of Settings that is still reading shows a thin empty strip under its heading

case: F02-SETTINGS-wait   screen: Settings: Bluetooth, Wi-Fi, Sound, Startup apps, Firewall, My apps, Battery usage, Privacy details, Troubleshoot   build: published image 2026.12.21   browser: -
steps: open Settings on one of these pages on a computer that needs a moment to answer.
expected: the heading, and the card as soon as there is something in it.
actual: a card without rows, drawn as a thin rounded line, that becomes a real card a moment later.
evidence: tools/test_settings.py, the B698 line: "paints nothing" gave 2 and 32 colours with the old code, 1 and 1 with the new.
fixed in: 35672cd

## B699 [medium] [fixed] The service that lets Store apps choose files holds up the whole portal at sign-in

case: E-PORTAL-start   screen: signing in, "Open" and "Save" of apps from the Store   build: published image 2026.12.21   browser: -
steps: sign in on a slow or very busy computer; open an app from the Store and choose "Open".
expected: the portal is there right after signing in, and the window "Open" comes.
actual: xdg-desktop-portal waits until the service has loaded Qt and its window. In the test computer (very slow) that took longer than 25 seconds: "Failed to create file chooser proxy", and the portal itself was stopped after 45 seconds, four times in a row.
evidence: in the image with a busy processor the portal needed 5.6 to 12.9 s, of which 3 to 10 s for this service, and 4.2 to 7.9 s after; quiet 1.1 to 1.2 s and 0.7 to 0.9 s. The service: 0.31 s of processor and 82 MB before, 0.08 s and 21 MB after. tools/test_kiezer.py, the B699 lines.
fixed in: dedd985

## B700 [medium] [fixed] On nearly every card in the Store the description stops after a few words

case: F-STORE-cards   screen: Store: Explore, every topic, My apps   build: published image 2026.12.21   browser: -
steps: open the Store in the window that it has by itself, or full screen on a laptop of 1366 px.
expected: you can read what an app does, and where it comes from when that is not Flathub.
actual: three cards next to each other with one line each: "Email and calen…", "Letters, spread…". At 1366 px 230 of the 272 descriptions were cut (Dutch at 1440 px: 247), and "Downloaded from … (not from Flathub)" on every card that has it.
evidence: tools/test_store_catalogus.py, the B700 lines: every topic at 75 to 150 %, in half of the screen and with Large text, in both languages; 0 of 273 cut now.
fixed in: 42bbb53

## B701 [low] [fixed] With a contrast theme you do not see which tool, view, option or tab is on
case: UIL02   screen: title bars (open tab, view of Files, Details in Photos), Text Editor > Find, Photos > Crop, PDF reader > Fill in and sign, Capture, Music   build: ebaab775   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: turn on a contrast theme and open two files in Text Editor, press Ctrl+F and click Aa; then walk through the tools of the PDF reader with Tab, also in light and dark
expected: you see which tab is open and what is on, and where the keyboard is
actual: open tab, options and tools that are on look (nearly) like the others: 1.0 to 1.3:1. The ring of the keyboard does not show on a chosen tool of the PDF reader, on Contents, Pages, the signature and the shapes of Crop, in any theme
evidence: tools/test_contrast_themes.py
fixed in: ab8affa

## B702 [medium] [fixed] The columns view of Files did not work with only the keyboard, and Right and Enter opened "/"
case: found next to B683   screen: Files (columns view)   build: 0f98ae5   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Open Files in a folder and choose the columns view. 2. Press Tab until you are in the files. 3. Press Down, Right and Enter. 4. Click a folder, press Right, Right and quickly Down. 5. Press Enter on a file, and Enter on a folder and then Down.
expected: Tab brings you to the first row with the ring. Down and Up go through the column, Right goes into a folder, Left goes back, and Enter opens the row that you are on. After a folder opens the arrows go on there.
actual: No ring and Down did nothing. Right chose the top of the whole computer, "/", and Enter opened that. Quick keys came back in the old column, Enter opened a file twice, and after Enter on a folder, Alt+Up or Alt+Left no key worked any more until a click. Tab skipped the bar with Open, Copy and Delete.
evidence: tools/test_files.py "B702" (seven checks, all fail before), also in the real image (Qt 6.11.3); repro/NEW_columns_keys.py; pictures in light, dark and two contrast themes
fixed in: d143d9e

## B703 [low] [fixed] Every live picture of a window writes a warning to the journal

case: E-TASKBAR-preview   screen: taskbar, the picture above an app that you point at   build: published image 2026.12.21   browser: -
steps: point at an app with an open window on the taskbar and look in the journal.
expected: nothing.
actual: "LiveThumbnail.qml:38:9 Parameter "nodeId" is not declared. Injection of parameters into signal handlers is deprecated", every time. The way it was written stops working in the next big version of Qt.
evidence: tools/test_taskbar.py, the B703 line; seen in the journal of the test computer.
fixed in: ddeaa77

## B704 [low] [fixed] With the keyboard there was one place in Music and the Calculator where you could not see where you were
case: found while fixing   screen: Music and the Calculator   build: 26ab2122   browser: BugOS source (Qt 6.12, offscreen)
steps: go through the window of Music, or of the Calculator, with Tab
expected: every place that Tab brings you to shows that you are there
actual: once in every round nothing on the screen showed it, because the window itself had the keyboard (in Music after Mute); and on the pages of Music five texts under a title began 4 px to the left of it
evidence: tools/test_accessible_names.py, tools/test_muziek.py
fixed in: d94ab2e a61c0aa

## B705 [low] [fixed] A screen reader calls the menu button of a window a check box

case: E-TITLEBAR-menu   screen: the title bar of every app: the menu button and the magnifier   build: published image 2026.12.21   browser: -
steps: turn on the screen reader, open Files and press Tab to the button with the three lines.
expected: "Menu, button", and what comes out is a menu.
actual: "Menu, check box, not checked": the button was made checkable only to look pressed while its menu is open.
evidence: tools/test_titlebar.py, the B705 lines, in the five kinds of window.
fixed in: 608ea0b

## B706 [low] [fixed] The button that opens your folder stops the window when that folder is on a drive that is off

case: E-DRIVE-off   screen: Music (Open Music folder), Settings > Captures and Nearby sharing (Open folder)   build: published image 2026.12.21   browser: -
steps: have your Music, Videos or Downloads folder on a network drive, turn that drive off, and choose the button.
expected: Files opens and says that the drive does not answer; the window that you were in goes on.
actual: the window stood still for good: it made the folder itself first. On Captures nothing opened at all.
evidence: tools/test_muziek.py, tools/test_captures.py and tools/test_phone_link.py, the B706 lines, with a drive that does not answer.
fixed in: 9224963

## B707 [medium] [fixed] In the columns view of Files the folder that you are in goes away (a search, or another program), and the next column shows "/"
case: Files, columns   screen: Files, View > Columns   build: d143d9e   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Open a folder in Files and choose Columns. 2. Click a folder, then a file in it. 3. Remove or rename that folder with another program (or type something in the search box that does not match it). 4. Press Down, then Enter. Also: remove the last file of a folder in the columns, then press an arrow key, and Delete.
expected: You are on the row next to the folder that went away, or on the folder that is empty now; the columns, the preview and the path at the top follow; nothing is chosen until you choose it.
actual: The second column showed the top of the computer ("/") with the old preview beside it, and Enter opened "/"; the path at the top kept the name of the removed folder. After the last file went away no row was current, the arrows did nothing, and the folder itself counted as chosen: one more Delete put it in the trash.
evidence: tools/test_files.py, block B707 (7 checks, all fail on d143d9e); repro/NEW_columns_keys.py REPO DIR "click:Trips click:a.txt rm:Trips/a.txt rm:Trips/b.txt Delete wait"
fixed in: c3dfba2

## B708 [low] [fixed] The preview beside the columns of Files stands on a hard white strip, with two scroll bars that have nothing to scroll
case: Files, columns   screen: Files, View > Columns, the preview at the right   build: d143d9e   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Open a folder in Files and choose Columns. 2. Click a file. 3. Look at the column with the preview, in the light and in the dark theme. 4. Do the same with a file with a long name without spaces, and with Large text.
expected: The preview stands on the page, without scroll bars as long as it fits, and the whole name is readable.
actual: The preview stood on a strip of the colour of a list (white in the light theme), with a scroll bar at the side and one at the bottom that had nothing to scroll. A long name without spaces was cut off at both ends, and "3.0 kB" broke off between the number and the unit.
evidence: tools/test_files.py, block B708 (3 checks: light, dark, two contrast themes, a long name, a low window, large letters; all fail before), pictures before and after
fixed in: 7b207b2

## B709 [low] [fixed] A snip is lost when Pictures is on a drive that does not answer

case: E-DRIVE-off   screen: Snipping tool   build: published image 2026.12.21   browser: -
steps: have your Pictures folder on a network drive, turn that drive off, press Print Screen, choose a part and press Enter; paste it somewhere.
expected: the snip is on the clipboard, and you hear that it could not be saved.
actual: the tool stood still for good while it saved. Nothing could be pasted, there was no message, and the next Print Screen did nothing.
evidence: tools/test_knip.py, the B709 lines, with a drive that does not answer: 1.5 s for the first snip, nothing for the next one.
fixed in: a9be3b3 2ef27ca

## B710 [medium] [fixed] In the list of an archive, the contents of a PDF and the folders of the Text editor you do not see where the keyboard is

case: E-KEYBOARD   screen: Archives, the PDF reader, the Text editor, Music, Backup, Settings > Update details, Task Manager   build: 0a48864f   browser: Qt 6.11.3
steps: open an archive, press Tab until its list has the keyboard, and go up and down. The same in the contents of a PDF, and in the open folder of the Text editor.
expected: the ring for the keyboard is around the row that you are on, as docs/BRAND.md says.
actual: nothing showed where you were. In the other lists the ring was around the whole list. In front of the chosen chapter of a PDF stood a red block with square corners.
evidence: tools/test_accessible_names.py opens every program with a file now and compares the pictures; tools/test_contrast_themes.py section N; a rule in tools/test_design_rules.py for every new list.
fixed in: 39bbba2

## B711 [low] [fixed] On the desktop you hardly see in a contrast theme which icon is chosen

case: E-CONTRAST-7   screen: the desktop   build: 0a48864f   browser: Qt 6.11.3
steps: choose the contrast theme Desert and click an icon on the desktop.
expected: you see clearly which icon is chosen, and you can read every name.
actual: a soft red shade over the wallpaper, and white names with a dark edge on a light wallpaper.
evidence: tools/test_shell.py.
fixed in: 66113ff

## B712 [medium] [fixed] Some places that you reach with Tab show nothing at all

case: E-KEYBOARD-2   screen: the Store, the PDF reader, Photos, Compare in the Text editor, Task Manager > Performance   build: 0a48864f   browser: Qt 6.11.3
steps: go through these windows with only the Tab key, with a file open; in the Store on the page of one subject.
expected: you always see where you are, and nothing moves because of it.
actual: nothing to be seen on the sidebar of the Store, the pages of a PDF and the buttons on its dark bar, the photo, the strip of arrows in Compare, and in a contrast theme on the chosen tile of Performance. "Open" on a card of the Store became 2 px bigger. The search field and the list of commands in the Text editor had no name for a screen reader.
evidence: tools/test_accessible_names.py: 2471 places in 37 windows.
fixed in: c6a156e

## B713 [low] [fixed] You hardly see your own signature in the PDF reader in the dark themes

case: E-CONTRAST-8   screen: the PDF reader, Sign   build: 0a48864f   browser: Qt 6.11.3
steps: choose Dark mode, draw a signature and open Sign again.
expected: you see your signature in the list.
actual: dark blue ink on a dark surface, 1.2:1.
evidence: tools/test_contrast_themes.py (O).
fixed in: eaeb81e

## B714 [low] [fixed] A click on the notification of a screenshot that is gone does nothing

case: E-NOTIFICATION-gone   screen: Snipping tool, the notification of a screenshot   build: published image 2026.12.21   browser: -
steps: make a screenshot, move or delete the file, and click its notification (or "Edit" on it).
expected: a short message why nothing opens.
actual: nothing at all.
evidence: tools/test_knip.py, the B714 lines: gone, no picture, and on a drive that does not answer.
fixed in: 57e0c14

## B715 [medium] [fixed] With Files open, its list keeps the colours of the theme before when light and dark change

case: E-THEME   screen: Files, the list and the columns   build: 0a48864f   browser: Qt 6.11.3
steps: open Files with the list view, and choose Dark mode in the quick menu.
expected: the whole window is dark.
actual: the headings of the list and the lines between the columns stayed white.
evidence: tools/test_files.py goes from light to dark, back and to a contrast theme with the window open; 31 states of all programs compared in the built image.
fixed in: 6bec33f

## B716 [medium] [fixed] Beside the columns of Files a photo that takes longer than 0.3 s to read never came
case: found with B702   screen: Files (columns view, the preview beside the columns)   build: 2ef27ca   browser: BugOS source (Qt 6.12, offscreen)
steps: 1. Open a folder with a big photo in Files (a HEIC of a phone, or a photo on a slow drive) and choose the columns view. 2. Click the photo and wait.
expected: The icon of the file first, and the photo as soon as it is read.
actual: The icon stayed for good. The columns stopped the reading of the new photo instead of that of the photo that you left.
evidence: tools/test_files.py "B716" (fails before); repro/NEW_columns_slow_photo.py (a photo that takes 1 s, after 3 s still the icon)
fixed in: 1673398

## B717 [low] [fixed] Settings > Taskbar has three cards with nothing to choose, and Keep awake is only in the quick menu

case: E-WORDS-taskbar   screen: Settings > Taskbar, Settings > Power   build: 0a48864f   browser: -
steps: open Settings > Taskbar and read the cards "Pin apps", "Quick menu" and, on the classic desktop, "Several screens". Then look for Keep awake in Settings.
expected: a page of Settings shows what you can choose; a switch of the quick menu is in Settings too.
actual: three cards only explained something, and Keep awake could not be found in Settings.
evidence: tools/test_settings.py, tools/test_quickmenu.py.
fixed in: cf2a083

## B718 [low] [fixed] The cards on Settings > Taskbar stand under each other, each as wide as the page

case: E-LAYOUT   screen: Settings > Taskbar   build: 0a48864f   browser: -
steps: open Settings > Taskbar in a window of 1280 px.
expected: two cards next to each other, as on the other pages.
actual: eleven cards under each other with a small choice in each: more than two screens to scroll.
evidence: tools/test_settings.py.
fixed in: 1b1711e

## B719 [medium] [fixed] Text Editor, contrast themes: you could not read the text that you select, nor the word that Find has found
case: UIL02   screen: Text Editor, with a contrast theme (Settings > Easier to see > Contrast themes)   build: 676b7b14   browser: BugOS 2026.12.21 (Qt 6.11, offscreen)
steps: Turn on a contrast theme, open a text in Text Editor and select a word. Or press Ctrl+F and type a word that is in the text. Or compare two files.
expected: You can read the selected text (7:1) and see where it is (3:1), also for what Find has found and for what differs in Compare.
actual: White letters on a bright surface: 1.4:1 in Aquatic and Dusk, 1.5:1 in Desert, 1.8:1 in Night sky. The other found words, the changed words and the numbers of changed lines had a tint of 1.2:1 to 2.7:1. In Night sky selected text in the search field of a title bar and in the path of Files was 6.4:1; the selected page number of the PDF reader could hardly be seen in Desert (1.4:1).
evidence: tools/test_contrast_themes.py
fixed in: 453c128

## B720 [medium] [fixed] Files opens with the keyboard in the sidebar

case: E-KEYBOARD-files   screen: Files, the Open window   build: 0a48864f   browser: Qt 6.11.3
steps: open Files and press the first letter of a file, or an arrow.
expected: the keyboard is in the files, as in every other file manager; the first arrow chooses the first file.
actual: nothing happened until you clicked in the files. After that the first arrow went to the second file, also in the Open window.
evidence: tools/test_files.py, tools/test_kiezer.py.
fixed in: c1e594d

## B721 [low] [fixed] A word that Find points out in the Terminal cannot be read in the contrast themes

case: E-CONTRAST-9   screen: the Terminal   build: 0a48864f   browser: Qt 6.11.3
steps: choose the contrast theme Aquatic, open the Terminal, press Ctrl+Shift+F and look for a word.
expected: you can read the word, and see which one Find is at. So with the text that you select.
actual: 1.2:1 for a found word, and 1.1:1 for a selection in a light terminal.
evidence: tools/test_terminal.py: 6 themes and 3 colours of the terminal.
fixed in: 6ca60ac

## B722 [low] [fixed] In a low window the details of a photo lie over each other

case: E-SMALL   screen: Photos, Details   build: 0a48864f   browser: -
steps: open Details in a window of 480 px high, with a photo with a long name.
expected: everything can be read.
actual: the lines lay over each other and over the buttons, and the end of the name was cut off.
evidence: tools/test_fotos.py.
fixed in: 47f9f53 b270699

## B723 [medium] [fixed] The PDF reader does not open with a PDF on a network drive that is off

case: E-SILENT-pdf   screen: PDF reader   build: 0a48864f   browser: Qt 6.11.3
steps: open a PDF on a network drive, turn the drive off and go to the next page; or open the PDF reader with the drive off.
expected: the window works on and says that the drive does not respond.
actual: the window never came, also when only a PDF of the last time was on that drive. With the PDF open the window stood still for good, and closing never ended.
evidence: tools/test_pdf.py with tools/fake_silent_drive.py.
fixed in: 0641563

## B724 [medium] [fixed] Photos does not open with a photo on a network drive that is off

case: E-SILENT-photos   screen: Photos   build: 0a48864f   browser: Qt 6.11.3
steps: open a photo on a network drive with the drive off; or turn it off with the photo open and go to the next one.
expected: the window is there and says that the drive does not respond.
actual: the window never came; with a photo open it stood still for good at the next photo, a rotation, a crop or a delete.
evidence: tools/test_fotos.py with tools/fake_silent_drive.py.
fixed in: 5372000

## B725 [medium] [fixed] Music does not open with a song on a network drive that is off

case: E-SILENT-music   screen: Music   build: 0a48864f   browser: Qt 6.11.3
steps: double-click a song, a folder or a playlist on a network drive that is off.
expected: the window is there and says that the songs cannot be reached.
actual: there was never a window, and with Music open the window stood still for good.
evidence: tools/test_muziek.py with tools/fake_silent_drive.py.
fixed in: 15886ae

## B726 [medium] [fixed] Archives does not open with an archive on a network drive that is off

case: E-SILENT-archives   screen: Archives   build: 0a48864f   browser: Qt 6.11.3
steps: open an archive on a network drive that is off; or turn the drive off while you extract, and choose Stop.
expected: the window is there, says that the drive does not respond, and Stop works.
actual: the window never came. With the archive open it stood still at the first click on a file, and Stop and closing waited for the drive. A drive that went away halfway made the archive "damaged".
evidence: tools/test_uitpakken.py with tools/fake_silent_drive.py.
fixed in: ef4acc0

## B727 [medium] [fixed] Files goes on showing the files of a folder that is gone

case: E-GONE   screen: Files, the Open and Save windows   build: 0a48864f   browser: Qt 6.11.3
steps: open a folder in Files, and rename or delete that folder in another program.
expected: Files goes to the folder above it and says that the folder does not exist any more.
actual: Files went on showing the files that had been in it, and the Open and Save windows too; with a network drive in the list it said "This folder is empty".
evidence: tools/test_files.py, tools/test_kiezer.py.
fixed in: c99da9c

## B728 [medium] [fixed] A hidden folder stays in the list after you leave it, and Ctrl+H brings you to the top of the computer

case: E-HIDDEN   screen: Files, the Open and Save windows   build: 0a48864f   browser: Qt 6.11.3
steps: 1. Go to a hidden folder (App data > Settings) and back. 2. Go there in the columns view and press Ctrl+H twice.
expected: 1. The hidden folder is not in the list. 2. You stay in the folder.
actual: 1. It stayed in the list for as long as the window was open, and Ctrl+H did not hide it. 2. You were at "/"; with a network drive in the list of drives an error.
evidence: tools/test_files.py, tools/test_kiezer.py. With 10,000 files Ctrl+H takes 0.1 s, was 1 to 2 s.
fixed in: c6d9d3f

## B729 [medium] [fixed] In the columns view a new folder and what you paste come in another folder than the one you are in

case: E-COLUMNS   screen: Files, columns   build: 0a48864f   browser: Qt 6.11.3
steps: open the columns view, go two folders deeper and choose New folder, or paste.
expected: it comes in the folder that the path at the top shows.
actual: it came in the folder of the first column. Move to, Copy to, a new window, Ctrl+L and the line at the bottom were about that folder too.
evidence: tools/test_files.py.
fixed in: 175f2f0

## B730 [low] [fixed] After a rename nothing is chosen any more

case: E-RENAME   screen: Files   build: 0a48864f   browser: Qt 6.11.3
steps: 1. Rename a file and press F2 or Delete. 2. Choose New folder and go up at once.
expected: 1. The file is still the chosen one. 2. Nothing is chosen.
actual: 1. Nothing was chosen, so the key did nothing. 2. The new folder was chosen where you did not see it, and Delete would have taken it.
evidence: tools/test_files.py.
fixed in: 4dc82c1

## B731 [low] [fixed] Quarantine does not open when one of your apps is on a network drive that is off

case: E-SILENT-quarantine   screen: Quarantine; the lists of apps in Task Manager, the Store, Settings and Files   build: 0a48864f   browser: Qt 6.11.3
steps: put a shortcut to a starter on a network drive in the folder with your own starters, turn the drive off and open Quarantine.
expected: the window opens, without that app.
actual: the window never came.
evidence: tools/test_quarantaine.py with tools/fake_silent_drive.py.
fixed in: 5825a7d

## B732 [medium] [fixed] In the columns view the bar of buttons lies over the last files

case: E-COLUMNS-2   screen: Files, columns   build: 0a48864f   browser: Qt 6.11.3
steps: open a folder with more files than fit in the columns view, go to the end and click the last file.
expected: you see the file that you clicked.
actual: the bar with Open, Copy, Cut, Rename and Delete lay over it, and over the last lines of the preview in a low window.
evidence: tools/test_files.py.
fixed in: 8556be8

## B733 [medium] [fixed] Backup does not open with a network drive in /media that is off

case: E-SILENT-backup   screen: Backup   build: 0a48864f   browser: Qt 6.11.3
steps: mount a network drive in /media (from /etc/fstab), turn it off and open Backup; or turn it off during a backup and choose Stop.
expected: the window is there; that drive is not in the list until it answers; Stop works.
actual: the window never came, or stood still for good as soon as the drive went off. Stop and closing waited for the drive.
evidence: tools/test_backup.py with tools/fake_silent_drive.py.
fixed in: cee9647

## B734 [medium] [fixed] BugOS Switch does not open with a network drive in /media that is off

case: E-SILENT-switch   screen: BugOS Switch, the last page of Welcome   build: 0a48864f   browser: Qt 6.11.3
steps: mount a network drive in /media, turn it off and open BugOS Switch.
expected: the window is there, and finds the stick with your files.
actual: the window never came.
evidence: tools/test_switch_stick.py with tools/fake_silent_drive.py.
fixed in: 9562fc9

## B735 [low] [fixed] Compress on a big folder shows nothing for seconds, or a minute

case: E-BIG   screen: Archives   build: 0a48864f   browser: Qt 6.11.3
steps: choose Compress on a folder with 31,000 files.
expected: the window is there at once and counts in the background.
actual: the files were counted in the thread of the window, twice: 3.5 s on a fast disk, a minute on a slow one, with nothing on the screen.
evidence: tools/test_uitpakken.py.
fixed in: f34e161

## B736 [medium] [fixed] Installing a big AppImage from a USB stick freezes its window

case: E-APPIMAGE   screen: the window for a downloaded program   build: 0a48864f   browser: Qt 6.11.3
steps: open an AppImage of 1 GB on a USB stick and choose Install, or Just open.
expected: the window says how far it is, and Cancel stops it.
actual: the window stood still until the copy was there, a minute or more. What an install that was cut off left behind stayed, and a program from a stick with FAT ran from a copy in the memory that nobody took away.
evidence: tools/test_programmas.py.
fixed in: 2df05ff

## B737 [low] [fixed] Android apps and Share do not open with a file on a network drive that is off

case: E-SILENT-share   screen: Android apps, Share   build: 0a48864f   browser: Qt 6.11.3
steps: choose Share, or open an .apk, on a network drive that is off.
expected: the window is there and says that the drive does not respond.
actual: there was never a window; Android apps stood still for good when it was open already.
evidence: tools/test_phone_link.py, tools/test_android.py with tools/fake_silent_drive.py.
fixed in: d714639

## B738 [low] [fixed] With Large text the buttons are not round any more

case: E-LARGE   screen: every program   build: 0a48864f   browser: -
steps: turn on Large text and look at a button, also in a question window.
expected: buttons with round ends, that grow with their letters.
actual: straight pieces at the sides, and a ring for the keyboard of another shape. The buttons in a question window did not grow.
evidence: tools/test_native_layout.py.
fixed in: 2195b51

## B739 [low] [fixed] Startup apps stays empty when a starter is on a network drive that is off, and Settings does not end

case: E-SILENT-settings   screen: Settings > Startup apps; Open with, notifications, the firewall   build: 0a48864f   browser: Qt 6.11.3
steps: put a shortcut to a starter on a network drive in the folder with your own starters, turn the drive off and open Settings > Startup apps.
expected: the page shows the other apps.
actual: the page stayed empty, and Settings stayed behind after you closed it.
evidence: tools/test_settings_meer.py with tools/fake_silent_drive.py; all 42 pages opened with the drive off.
fixed in: a4baa78

## B740 [high] [fixed] After signing in the desktop does not come when Documents is on a network drive that is off

case: E-SILENT-signin   screen: signing in   build: 0a48864f   browser: systemd 259
steps: let Documents (or Music, Pictures, Desktop) be a folder on a network drive, turn the drive off and sign in.
expected: the desktop comes.
actual: nothing came, or only after minutes: a service that has to end before the desktop starts waited for that drive.
evidence: tools/test_os_system.sh, and the services with a real systemd: the next one starts after 2 s, before not within 15 s.
fixed in: 4505129

## B741 [low] [fixed] An open page of Settings jumps when light and dark change

case: E-THEME-2   screen: Settings, Welcome, Windows programs, Cloud backup, the PDF reader   build: 35672cda   browser: Qt 6.11.3
steps: open a page of Settings and choose Dark mode in the quick menu.
expected: only the colours change.
actual: every card got 2 px higher, and a text that just fitted went on in a second line.
evidence: tools/test_contrast_themes.py, tools/test_pdf.py.
fixed in: 78c25e3

## B742 [low] [fixed] Show in folder in a browser opens a folder in which you see nothing chosen

case: E-SHOW   screen: Files   build: 0a48864f   browser: Qt 6.11.3
steps: choose Show in folder on a download, with a few thousand files in Downloads.
expected: the file is chosen and you see it.
actual: it was chosen while the folder was still being read; the files that came in front of it pushed it off the screen.
evidence: tools/test_files.py; nine cases with 10,000 files, all in sight.
fixed in: b0907aa

## B743 [high] [fixed] After the build brought Fedora's updates, SELinux did not know the home folders any more

case: V-04   screen: signing in to a new account; found in a virtual computer   build: 66113ff2 (this branch only, never published)   browser: Fedora 44, selinux-policy-targeted 44.13
steps: build the image with build_files/updates.sh and look what label SELinux gives a home folder: matchpathcon /var/home/sam
expected: user_home_dir_t, as in the base image. The rules of the new package are the ones in use.
actual: default_t: with SELinux on, the sign-in screen may not write in the folder of a new account. The update of the package put its own list of places back, without what the base image had changed in it, and its new rules stayed in a folder that never reaches a computer.
evidence: tools/test_edges.py (six cases), two checks in tools/test_image.sh, and updates.sh on the real base image: 375 packages updated, the right labels, 1274 of 1274 files with rules are the new ones. The build now stops when SELinux does not know the home folders.
fixed in: a31acbf

## B744 [low] [fixed] A PDF that is open keeps a light area next to its pages when you choose the dark theme

case: V-02   screen: the PDF reader; found in a virtual computer   build: 66113ff2   browser: Qt 6.11.3, Plasma 6.8.4
steps: open a PDF in the light theme and choose Dark mode in the quick menu.
expected: the area next to the pages gets dark too.
actual: it stayed light grey. KDE puts its own style in the open programs as well; when BugOS puts its own back, Qt gives the view the colours of before the change.
evidence: tools/test_pdf.py.
fixed in: 1fa5904

## B745 [medium] [fixed] Alt + Shift + PrtSc does nothing when you let go of Shift first

case: V-02   screen: the desktop, the shortcut that turns the contrast theme on and off; found in a virtual computer   build: 66113ff2   browser: Fedora 44, kernel 7.3.10
steps: press Alt + Shift + PrtSc and let go of PrtSc, Shift and then Alt.
expected: the contrast theme goes on, or off again.
actual: nothing. The kernel keeps Alt + PrtSc to itself (an emergency key) until Alt goes up and then passes it on without Shift. Letting go of Alt first worked.
evidence: tools/test_sneltoetsen.py H5, a check in tools/test_image.sh, and the same keys in the virtual computer before and after the setting.
fixed in: 14da271

## B746 [high] [fixed] Show desktop (Win + D) gives a black screen

case: V-02   screen: the desktop; found in a virtual computer   build: 66113ff2   browser: Fedora 44, KWin 6.8.4
steps: open a few windows and press Win + D.
expected: the windows go away and you see the wallpaper, your icons and the taskbar. Alt + F4 on the desktop asks what to do.
actual: a black screen without a taskbar. KWin hides every window that is not a desktop or a taskbar, and the shell did not say that it is one. The desktop did not listen to the keyboard either.
evidence: tools/test_shell_dbus.sh, tools/test_shell.py, tools/test_kwin_bugos.py, and Win + D in the virtual computer before and after.
fixed in: a3c4dcd

## B747 [low] [fixed] On the Keyboard page the last letter of the hint in the test field is cut off in Dutch

case: E-FIT-1   screen: Settings > Keyboard, the field to try the repeat of a key   build: 66113ff2   browser: Qt 6.12.1 and BugOS's own letters, as on GitHub
steps: open Settings > Keyboard in Dutch on a computer that only has BugOS's own Inter.
expected: "Houd hier een toets ingedrukt" fits in its field.
actual: the text is two pixels wider than its room, so the last letter was cut.
evidence: tools/test_native_layout.py with the letters and the Qt of GitHub.
fixed in: c09658d

## B748 [high] [fixed] The overview of your windows and the suggestions after a snap never work

case: V-02   screen: the desktop, Win + W and Win + Tab, four fingers up, a window against the left or right edge; found in a virtual computer   build: 0a48864f   browser: Fedora 44, KWin 6.8.4
steps: open two windows and press Win + W. Press Win + Left.
expected: all open windows side by side, with search. After the snap: your other windows as suggestions for the other half.
actual: nothing, on every computer. Both parts were in a folder where KWin never looks (kwin-wayland/effects). The tests loaded the files themselves, and the check of the image only asked whether they were there.
evidence: tools/test_kwin_bugos.py, a check in tools/test_image.sh with KDE's own kpackagetool6, and both in the virtual computer before and after.
fixed in: 020bd58

## B749 [medium] [fixed] Without a graphics card there is no overview and there are no suggestions after a snap

case: V-02   screen: the desktop in a virtual computer   build: 66113ff2   browser: Fedora 44, KWin 6.8.4
steps: start BugOS in a virtual computer without a graphics card and press Win + W.
expected: the overview opens.
actual: nothing. KWin leaves out every effect that is written in QML or JavaScript when the processor draws the screen: 9 effects instead of 25.
evidence: tools/test_kwin_bugos.py, a check in tools/test_image.sh, and the virtual computer before and after.
fixed in: d566ae8

## B750 [high] [fixed] With the overview open, a locked screen keeps showing your windows

case: V-02   screen: the lock screen; found in a virtual computer   build: 66113ff2, after B748   browser: Fedora 44, KWin 6.8.4
steps: open the overview with Win + W and lock the screen with Win + L.
expected: the lock screen.
actual: the last picture of the overview stayed, with the contents of your windows, also after the screen had been off. The computer was locked, but anyone who walked by could read along, and you did not see where to type your password. It never reached a computer: before B748 the overview did not open.
evidence: tools/test_overview.py, tools/test_snap_assist.py, a check in tools/test_image.sh, and Win + L in the virtual computer before and after.
fixed in: ee70bf2

## B751 [medium] [fixed] Win + Tab goes to another window instead of opening the overview

case: V-02   screen: the desktop, the keyboard; found in a virtual computer   build: 66113ff2, after B748   browser: Fedora 44, KWin 6.8.4
steps: press Win + Tab.
expected: the overview, as in Windows.
actual: the same as Alt + Tab. KDE's own switcher asks for both keys, and KWin gives a key to the first that asks.
evidence: tools/test_sneltoetsen.py, two checks in tools/test_image.sh, and the key in the virtual computer before and after.
fixed in: 9904049

## B752 [medium] [fixed] Hold Win + Tab a moment and the overview opens and closes again and again

case: V-02   screen: the overview; found in a virtual computer   build: 66113ff2, after B751   browser: Fedora 44, KWin 6.8.4
steps: press Win + Tab and hold the keys for a second or longer.
expected: the overview opens and stays.
actual: KWin repeats the shortcut while the keys are down, and every repeat opened or closed the overview.
evidence: tools/test_overview.py; in the virtual computer held for 3 seconds and then pressed six times: right every time.
fixed in: 0cce177

## B753 [medium] [fixed] What's new showed the numbers of the developers: "fix(B746): Win+D shows the desktop…"

case: C-05   screen: Settings, Updates, "What's in the update" and "What's new in your version"   build: 6504753   browser: PySide6 6.11
steps: 1. Build BugOS from this branch. 2. Open Settings, Updates on a computer that finds the update.
expected: what changed, in words for the person who uses the computer; and how many more changes there are.
actual: every line began with the kind and the number of the commit, reports and the website were in between, and of 725 changes it counted 200. Found before the update went out: it never reached a computer.
evidence: tools/test_update_progress.py, five checks; the real list of this update read line by line, and the page looked at with it.
fixed in: b34d820

## B754 [low] [fixed] "Show all" under What's new held up Settings for two seconds

case: C-05   screen: Settings, Updates   build: 6504753   browser: PySide6 6.11
steps: 1. Have a version with a long list of changes (200 lines). 2. Press "Show all".
expected: the list opens at once.
actual: the window stood still for two seconds, and again with "Show less": every line made the whole page count again.
evidence: tools/test_os_settings.py: 0.74 s and failing before, 0.05 s after; on the open page 1.9 s before, 0.06 s after.
fixed in: dc41af4

## B755 [low] [fixed] No Power mode in the first session of a new installation

case: C-06   screen: Settings, Power; the first start after installing   build: 0a48864 (published 2026.12.21)   browser: BugOS 2026.12.21 (virtual machine on GitHub, KVM)
steps: install BugOS and start it for the first time, with internet.
expected: Power mode is there, as after every other start.
actual: TuneD did not start: it needs ostree's lock for a moment, and the switch to signed updates, which starts in the same second, keeps that lock for minutes. After 45 seconds systemd stopped TuneD, and the first session had no Power mode.
evidence: the log of the update test on GitHub (run 51441045916: tuned.service failed with 'timeout', bootc waiting for the lock); tools/test_os_system.sh, two checks.
fixed in: 6787c0e

## B756 [low] [fixed] A TGA picture without a name was not always recognised

case: C-03   screen: the cover of a song, a picture that a program gives as bytes   build: 062caaa   browser: the finished image of BugOS for Nvidia on GitHub (Qt 6.11.3, KImageFormats 6.33)
steps: read a TGA from its bytes, so without a name, where Qt finds its plugin for cursors before the one for TGA.
expected: the picture.
actual: nothing. The file starts with the same four bytes as a cursor, so Qt called it a cursor of 256 x 256 without a picture. On a real computer the plugins stand in the order of their names, and there it went well. On the build machines of GitHub the order differs from one to the next: it stopped BugOS for Nvidia, and after that also ordinary BugOS on main (dfa5b6f), so that update was not published.
evidence: tools/test_pictures.py, with either plugin first: failing before, good after. Inside the image with the newest plugins and in random orders: 2 of 8 orders wrong before, 0 of 24 after, and the whole test good in 6 orders.
fixed in: 9d51439

## To check
Seen in this round, small, and not repaired yet:
- Photos writes "57 %" with a space in English.
- Store: Enter on a row of the list on the left while you are searching does nothing.
- Files: the page of an empty folder has no name for a screen reader; while you drag you see a general folder or paper, not the picture of the file itself.
- Files, columns view: you cannot drop files in a column (so designed).
- Task Manager, Performance: a disk that is plugged in later comes last with the Tab key.
- Music: the country of a radio station is in English, also in Dutch.
- The sentence about a network drive that does not answer comes late in a few rare places.
- Settings can say "That did not work" on a very slow computer after a change of theme that did work.
- Opening Start or a notification while the desktop is shown (Win + D) brings the windows back. KWin does that itself, in Plasma too.
- Shut down, Restart and Sign out in Start do nothing on a computer so slow that KDE's own question needs more than 3 seconds. KDE sets that limit.
- Sign out in the first seconds after signing in, while a service of the session is still starting, does nothing, and after that not at all in this
  session: KDE refuses it (seen on a very slow computer only; there the starting takes minutes).
- Sign-in screen: with the mouse on the picture of a person, the name in the small label lies over the edge of the password field.
- Win + Shift + Tab still goes back through the windows, as Alt + Shift + Tab does.
- Website: the language links in the footer have no underline, as the other links there.
- With an AMD processor the service mcelog, which only knows Intel, fails at every start. Nobody sees it; `systemctl --failed` names it.
Ideas, not faults:
- The keyboard on the screen (plasma-keyboard) takes 114 MB, also without a touch screen.
- The signs on the taskbar for backups and phones start a small program every 20 seconds; the shell could look by itself.
