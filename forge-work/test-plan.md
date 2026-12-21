# Test plan: BugOS

Build: 4ea7dcc  Date: 2026-12-21  Profile: static (website) + bootc OS image (shell, Settings, apps)  PWA: no
Runs against: http://localhost:8080, the website as `python3 -m http.server 8080 --directory website` serves it from this folder; the OS parts in their own test harnesses (offscreen Qt, a private D-Bus session with fakes for kglobalaccel, KWin and polkit). scope.py: exit 0
Served: python3 -m http.server 8080 on http://localhost:8080, from this folder (website/), branch ccr-868b04ff-9pisl5 (theirs: main); no service worker

Level: 4 (Thorough)

## How to run

- Unit and integration tests, on the host: each `tools/test_*.py` with `QT_QPA_PLATFORM=offscreen python3 tools/<name>.py`,
  the shell's C++ tests and D-Bus checks with `cmake -S shell -B build -DBUGOS_TESTS=ON && cmake --build build && bash tools/test_shell_dbus.sh build/bugos-shell`,
  `bash tools/test_os_system.sh`. CI runs the same list (.github/workflows/build.yml, 137 commands).
- End to end, the website at the Served address: `cd e2e && FORGE_BASE_URL=http://localhost:8080 npx playwright test --project=chromium`.
  The site has no accounts, so nothing is skipped for a missing password.
- The walk (every route of `forge-work/test/routes.json` at 390, 768 and 1440 px, light and dark):
  `cd e2e && FORGE_BASE_URL=http://localhost:8080 FORGE_INIT_SCRIPT=forge-work/test/theme.js FORGE_ROUND=r2 npx playwright test --project=walk`, then
  `python3 ../forge-check/walkcheck.py forge-work/test/walk.json`.
- Memory: the leak loops in tools/test_task_manager.py, test_download_apps.py, test_phone_link.py, test_settings.py and
  test_native_store.py (each drives the code thousands of times and counts what stays).

## Cases

| case | flow | type | steps | expected | auto | result |
| --- | --- | --- | --- | --- | --- | --- |
| W01-H1 | website: read and download | happy | open /, follow Download, switch to Dutch | the page, the ISO link, nl.html | e2e | pass |
| W01-E1 | | edge: keyboard only, phone width | Tab to Menu, Enter, Tab, Escape | focus moves into the menu, Escape closes it and returns to Menu | e2e (edge.spec) | fail B001, fixed, pass |
| W01-E2 | | edge: screen reader names | read the header links' names | the language link is named after what it shows | e2e (edge.spec) | fail B002, fixed, pass |
| W01-E3 | | edge: tap targets | measure every link at 390 px | 24 px or more | e2e (edge.spec) | fail B003, fixed, pass |
| W01-E4 | | edge: slow 3G, offline after load, 200% zoom, reduced motion | | readable, no broken layout, no motion | e2e (edge.spec) | pass |
| W01-N1 | | negative: unknown page | open /nope | a 404 page with a way home | e2e | pass |
| W01-S1 | | speed budget | LCP and transfer per page | within the default budget | e2e | pass (slowest LCP 276 ms) |
| P-01 | Settings: privacy and keyboard | promise | Privacy > Clipboard; Keyboard > Win + V | a clipboard history that works | unit | fail B004, fixed (hidden where it does not exist), pass |
| P-02 | Settings: keyboard shortcuts | promise | press each shortcut listed | each listed shortcut does what it says | unit + D-Bus | fail B005, fixed, pass |
| P-03 | Accessibility: Animation effects off | promise | open Start, quick menu, a notification | no animation | unit | fail B006, fixed, pass |
| P-04 | Accessibility: Double-click to open off | promise | click a desktop file once | it opens | unit | fail B007, fixed, pass |
| P-05 | Formats: 12-hour time | promise | pick English (United States) | taskbar and lock screen show 2:05 PM | unit | fail B008, fixed, pass |
| P-06 | Display > Theme | promise | look at the tiles | only choices that work | unit | fail B009, fixed, pass |
| P-07 | Taskbar style: Dock | promise | read the caption with the clock next to the apps | the caption matches the layout | unit | fail B010, fixed, pass |
| P-08 | Developer mode on | promise | open VS Code's terminal right after setup | a host shell | unit (test_os_system.sh) | fail B011, fixed, pass |
| P-09 | Drivers, Dutch | promise | read the hint | it names the page as it is called | unit | fail B012, fixed, pass |
| P-10 | Files: C:\Program Files\<name> | edge | type the path | an honest "not found" (no Programs folders by name) | unit | pass (by design) |
| L-01 | Task Manager App history, hours open | leak | 3000 short helper processes | history stays small, totals right | unit | fail B013, fixed, pass |
| L-02 | Downloads watcher, a long session | leak | 5000 cycles, many files | memory list capped | unit | fail B014, fixed, pass |
| L-03 | Phone Link, a day of transfers | leak | 8640 transfers | finished ones forgotten | unit | fail B015, fixed, pass |
| L-04 | Settings, every page in turn | leak | 1000 icon calls, 42 pages per round | icon painters flat | unit | fail B016, fixed, pass |
| L-05 | Questions in any app | leak | 20 questions | dialogs deleted | unit | fail B017, fixed, pass |
| L-06 | Store, many app pages | leak | 200 screenshots | at most 32 kept | unit | fail B018, fixed, pass |
| L-07 | Settings dialogs | leak | 100 openings | dialogs deleted | unit | fail B019, fixed, pass |
| L-09 | Taskbar, a long session | leak | open and close 300 windows | only open windows remembered | unit | fail B020, fixed, pass |
| L-10 | System tray, an app that redraws its icon | leak | 5 new pictures, then the app stops | old pictures freed | unit (C++) | fail B021, fixed, pass |
| L-11 | Shell under AddressSanitizer, LeakSanitizer and UBSan | leak | all C++ tests, and the shell driven for 240 s (notifications, tray, launcher, OSD, Win+P) | no leak, no undefined behaviour | manual | pass (one test read past a string, fixed: c89e3bc) |
| L-08 | Game watch, Task Manager window, Files, polkit agent | leak | 600 to 9000 cycles each | flat | manual (scratch harness) | pass |
| C-01 | the whole CI list | regression | 137 commands of build.yml | all pass | unit | pass, except where this machine lacks QtPdf or Plymouth's tools (below) |

auto: `e2e` (a Playwright spec), `unit` (the repo's own test scripts) or `manual`. result: `pass`, `fail B003` or `skipped: why`.

## Not tested

- The OS on real hardware or in a VM: the image was not built (no build without the owner's go). Every OS case ran in its test harness with fakes for KWin, kglobalaccel, polkit and PAM.
- test_edges, test_accessible_names, test_design_rules, test_teksteditor, test_print and test_pdf: this machine has no QtPdf; CI runs them.
- test_plymouth: needs Plymouth's tools; CI runs it.
- Memory on Python 3.14 (Fedora 44): measured on 3.12 with PySide6 6.12; one 3.12-only growth (interned /proc paths) is flat on 3.13 and later.
- The shell with real KWin windows, LayerShellQt, PipeWire thumbnails and GPU textures: the test model and Qt 6.12 offscreen stood in (Fedora ships Qt 6.10).
- Notifications: whether the shell's popups follow "Big letters" and "Mute notification sounds" was not traced.
- above level 4: every route in every state, hostile input on every field, two tabs at once, time zones and summer time, each spec run three times.

## Result

Cases: 30 run, 30 passed after the fixes (21 failed first), 0 skipped.
Bugs (the counts `../forge-check/bugs.py` prints): 0 critical, 1 high, 13 medium, 7 low;
0 open, 21 fixed, 0 wontfix.
`python3 ../forge-check/bugs.py forge-work/bugs.md`: exit 0.
The walk, round r2: 3 routes, 18 pages; findings left: 0 high, 0 medium, 0 low.
Slowest page: S01-home at 390 px, LCP 276 ms; budget: the default; speed measured on the static files as served.
Screenshots: shotcheck.py r1 r2: no layout change; the only pixels that moved are the footer language link (B003).
`python3 ../forge-check/walkcheck.py forge-work/test/walk.json`: exit 0.
Fixes you can see: 1 on the website, B003 in forge-work/test/shots/r1 and r2 (S01-home-390-light: 0.01%, box x 0 y 31749 w 390 h 59, on the footer language link); B001 and B002 change focus and names, not pixels, and their specs are the proof. The OS fixes (B004 to B012) show in the OS after the next update; their tests are the proof until then.
