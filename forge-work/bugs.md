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
fixed in: 0776191

## B021 [medium] [fixed] The tray keeps every old picture an app sends for its icon
case: L-10   screen: system tray, an app that draws its own icon   build: 9886c70   browser: bugos-shell, Qt 6.12 offscreen
steps: let a tray app send new icon pixels many times, then stop it
expected: only the current picture is kept, and it is freed when the app goes
actual: every picture stayed until a 400-entry cap (about 6.4 MB with 64 px icons)
evidence: shell/test/systeemvak_test.cpp
fixed in: 7ab6a1b

## To check
- test_native_layout "T-FIT 1.25" failed once with 4 tests running at the same time (Task Manager's status text measured while it refreshed); it passes on its own and in CI (one test at a time).
- Files drag image: a generic folder or paper drawing, not the item's own icon or thumbnail (cosmetic).
- Files address bar: C:\Program Files\<name> says it does not exist; Programs has no folders by name (by design, tested in test_files_windows.py).
- Website, dark first load: also fetches the 8 light screenshots (26 requests, 1.36 MB against 18 and 0.87 MB in light); within budget.
- Website footer: the language link loses its underline (.voet-pagina a overrides .talen a); as before this run.
- Notifications: whether the shell's popups follow "Big letters" and NotificationSoundsMuted was not traced.
