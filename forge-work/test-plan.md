# Test plan: BugOS

Build: 119e8f6  Date: 2026-12-23  Profile: static (website) + bootc OS image (shell, Settings, apps)  PWA: no
Runs against: http://localhost:8080, the website of this folder; the OS parts in their own test harnesses, in the image itself (built from this branch the way build.yml does it), and in a virtual computer. scope.py: exit 0
Served: python3 -m http.server 8080 on http://localhost:8080, from this folder (website/), branch ccr-868b04ff-9pisl5 (theirs: main); no service worker

Level: 5 (Exhaustive)

## How to run

- Unit and integration tests, on the host: the list of the job `controle` in .github/workflows/build.yml, 148 commands. One of them:
  `QT_QPA_PLATFORM=offscreen python3 tools/<name>.py`; the system scripts: `bash tools/test_os_system.sh`; the shell:
  `cmake -S shell -B build -DBUGOS_TESTS=ON && cmake --build build && bash tools/test_shell_dbus.sh build/bugos-shell`.
- The image: `bash tools/test_image.sh` inside a finished build (`build_files/build.sh`, then `bootc container lint`).
- End to end, the website at the Served address, every spec three times:
  `cd e2e && FORGE_BASE_URL=http://localhost:8080 npx playwright test --project=chromium --repeat-each=3`.
  The site has no accounts, so nothing is skipped for a missing password.
- The walk (every route of forge-work/test/routes.json at 390, 768 and 1440 px, light and dark):
  `cd e2e && FORGE_BASE_URL=http://localhost:8080 FORGE_INIT_SCRIPT=forge-work/test/theme.js FORGE_ROUND=r2 npx playwright test --project=walk`,
  then `python3 ../forge-check/walkcheck.py forge-work/test/walk.json`.
- Every repaired bug has a test that failed before the repair; its commit is behind "fixed in:" in forge-work/bugs.md.

## Cases

### The website (F01: read about BugOS and download it)

| case | flow | type | steps | expected | auto | result |
| --- | --- | --- | --- | --- | --- | --- |
| F01-H1 | read and download | happy | open / in light | loads, no console error, accessibility scan clean | e2e | pass |
| F01-H2 | | happy | the same in dark | scan clean | e2e | pass |
| F01-H3 | | happy | load every image, lazy ones too | all load, each has a text or is decorative | e2e | pass |
| F01-H4 | | happy | scroll through the whole page | every revealed part passes the scan | e2e | pass |
| F01-E1 | | edge | follow every link inside the page | the part exists | e2e | pass |
| F01-E2 | | edge | the light and dark button, then reload | switches, swaps the pictures, is remembered | e2e | pass |
| F01-E3 | | edge: phone, 390 px | open and close the menu | no sideways scrolling | e2e | pass |
| F01-E4 | | edge: keyboard | Tab, Enter, Space | menu, theme button and questions work | e2e | pass |
| F01-E5 | | edge | the light and dark slider with the arrow keys | moves | e2e | pass |
| F01-E6 | | edge | "pretend something goes wrong", then "Pick yesterday" | undone | e2e | pass |
| F01-E7 | | edge | full motion, scroll through | no errors | e2e | pass |
| F01-E8 | | edge: 1.5 s per request | open / | text before the fonts, nothing jumps | e2e | pass |
| F01-E10 | | edge: phone | menu open, drag the slider | fits, not covered, drags | e2e | pass |
| F01-N1 | | negative | storage blocked | page and theme button still work | e2e | pass |
| F01-N2 | | negative | open a page that does not exist | a 404, not the home page | e2e | pass |
| F01-N3 | | negative | run a script that is not ours | the Content-Security-Policy blocks it | e2e | pass |
| F01-L1 | | language | / and /nl.html | English is the default, the two link to each other | e2e | pass |
| F01-L2 | | language | /nl.html in light and dark | scan clean, the demo speaks Dutch | e2e | pass |
| F01-L3 | | language | images and links of /nl.html | all load, all lead somewhere | e2e | pass |
| F01-S1 | | hosting | 404 page, robots.txt, manifest | there | e2e | pass |
| F01-K1 to K6 | | keyboard only | switch, slider, demo, phone menu, questions, Tab through the whole page at 390 and 1440 px and back | every stop visible, in view and ringed, no trap | e2e | pass |
| F01-P1 | | PWA | look for a service worker | none, the manifest opens in the browser | e2e | pass |
| F01-A1 to A3 | | screen reader | /, /nl.html, /404.html: names, labels, opened states | each name holds the visible label; scan clean | e2e | pass |
| F01-X1 | | level 5: every state | menu open, demo broken, question open, on / and /nl.html, 390 and 1440 px, light and dark | accessible and fits | e2e | pass |
| F01-X2 | | level 5: hostile input | hostile and oversized values in the address and in the browser storage (the site has no form) | ignored | e2e | pass |
| F01-X3 | | level 5: two tabs | choose light in one, dark in the other | the last choice counts, neither breaks | e2e | pass |
| F01-X4 | | level 5: time | Auckland, New York, Amsterdam; both changes of summer time; midnight | the page says the same | e2e | pass |
| F01-X5 | | level 5: slow network | 0, 400 and 2000 ms per request | works before the pictures are in | e2e | pass |
| F01-X6 | | level 5: offline halfway | cut the connection | what you were looking at stays and works | e2e | pass |
| F01-X7, X8 | | level 5: no scripts | light and dark | every text and picture there; only the pictures of your theme are downloaded | e2e | pass |
| F01-X9 | | level 5: widths | 14 widths from 320 to 1280 px, also with wide text spacing | nothing falls off the screen | e2e | fail B685, fixed, pass |
| F01-X10 | | level 5: forced colours | Windows high contrast | controls keep outline and state | e2e | pass |
| F01-W1 to W10 | | plain walk, English and Dutch | the ten things a first-time visitor stumbled over (what the picture of BugOS Switch is, the steps from Windows, what happens to your files, the way back, which download, which file to open) | clear without help | e2e | fail B644 to B655, fixed, pass |

The specs above are 89 cases and ran three times: 267 passed, 0 failed, 0 skipped, in 10.8 minutes.

### The operating system

Every area was read line by line by someone who had not written it, driven in its harness, and tried with hostile, odd, very large and
missing input. "Image" = the finished image with its own Python 3.14, Qt 6.11.3, KWin 6.8.4 and systemd 259. "VM" = that image, installed
on a virtual disk and started. The numbers are the bugs that came out, all repaired.

| case | flow | type | what was done | auto | result |
| --- | --- | --- | --- | --- | --- |
| C-01 | the whole CI list | regression | 148 commands of build.yml | unit | pass, here and on GitHub (all 142 steps, commit 062caaa) |
| C-02 | the image builds | regression | build.sh, `bootc container lint` | manual | pass: exit 0; lint 14 passed, 1 skipped, 3 warnings |
| C-03 | the image is right | regression | tools/test_image.sh inside it | manual | pass for BugOS, on GitHub (commit 062caaa): 481 good, 0 not. BugOS for Nvidia there, and both on main (dfa5b6f): fail B756, fixed after that; the image with the repair has still to be built |
| C-04 | the tests with the image's own Qt and Python | regression | test_shell, test_pdf, test_fotos, test_uitpakken, test_programmas, test_kiezer, test_terminal, test_plymouth, test_pictures, test_accessible_names, test_design_rules, test_print, test_teksteditor | unit | pass: 12 of 13 whole; five checks of test_shell do not fit there (two expect a computer without KDE, three read Qt's own flag for a movement that has ended), no fault in BugOS |
| C-05 | the workflow on GitHub | regression | build.yml, by hand, on this branch | manual | fail B753, B754 (the list of changes that this workflow makes), fixed. 062caaa and dfa5b6f: all 142 checks good. 062caaa for BugOS also the build, the test in the image and the signature; the other three images stopped on the point of C-03 (B756), so nothing went out from main |
| C-06 | an installed BugOS goes over to this build | regression | update-test.yml on GitHub: 2026.12.21 to the trial build | manual | pass, 2026.12.21 to 062caaa: signed, updated, back to the old version, updated again; after each of the four starts the desktop, the files and the theme of the account were there, and nothing crashed in the new version. On the way: fail B755 (Power mode while an update starts together with the computer), fixed |
| V-01 | start the computer | VM | boot, sign-in screen, wrong and right password, desktop; sign out, and a new account for the first time | manual | fail B743, fixed, pass |
| V-02 | the desktop | VM | Start, quick menu, notifications, the keys that Settings lists (not the three for games: overlay, clip, recording), windows left and right, the overview, a second desktop, lock and unlock, light and dark, a contrast theme | manual | fail B744 to B746, B748 to B752, fixed, pass |
| V-03 | the apps | VM | Files, Settings, Store, Task Manager, Text editor, Photos, PDF reader, Snipping tool | manual | pass |
| V-04 | what runs in the background | VM | failed units, errors in the journal, the portal at the first try | manual | pass, apart from what belongs to this virtual computer: no start-up partition of its own (bootloader-update, grub-boot-success), a network certificate that it does not know (rpm-ostreed-automatic), and time limits because every instruction is imitated (tuned, kde-baloo, plasma-ksplash, orca). bugos-shell crashed once, inside Mesa's drawing on QEMU's newest imitated processor; not with an ordinary one |
| O-01 | Files, the file window, Archives, Backup | area | copy, move, undo, search, pins, columns, archives with hostile names, a full disk, a disk that goes away | unit + image | fail, 58 bugs, fixed, pass |
| O-02 | Text editor, Calculator, Terminal, Snipping tool, Start | area | 100 MB files, every encoding, every undo path, tabs, recordings | unit + image | fail, 48 bugs, fixed, pass |
| O-03 | PDF reader and Print | area | fill in, sign, protect, combine, white ink, broken files | unit + image | fail, 51 bugs, fixed, pass |
| O-04 | Photos, Music, Videos, recording | area | broken and hostile media, half screens, no sound card | unit + image | fail, 48 bugs, fixed, pass |
| O-05 | Settings and the library of every window | area | every page and row in both languages, light, dark and contrast, 100 to 200 %, keyboard only, names for a screen reader | unit + image | fail, 79 bugs, fixed, pass |
| O-06 | taskbar, Start, quick menu, notifications, desktop, overview, Alt+Tab, title bar | area | the QML and the C++ behind it, with a real KWin; AddressSanitizer, LeakSanitizer and UBSan | unit + image + VM | fail, 74 bugs, fixed, pass |
| O-07 | accounts, sign-in, family, fingerprint, encryption | area | every path of the password window, wrong and hostile answers | unit + image | fail, 31 bugs, fixed, pass |
| O-08 | network, sharing, phone, firewall, cloud backup | area | fake and hostile peers, lost connections, a network drive that is switched off | unit + image | fail, 32 bugs, fixed, pass |
| O-09 | displays, HDR, night light, sound, battery, power | area | the maths, every combination that rules another out, monitors that come and go | unit + image | fail, 24 bugs, fixed, pass |
| O-10 | games, controllers, Windows programs, Steam and the other launchers | area | fake launchers, broken configuration, Wine in the image | unit + image | fail, 36 bugs, fixed, pass |
| O-11 | Store, app permissions, updates | area | thousands of apps, no network, a full disk, a broken source | unit + image | fail, 23 bugs, fixed, pass |
| O-12 | system scripts, services, first start, uninstalling, reset | area | systemd units, polkit helpers with 1400 hostile argument lists, the live system | unit + image + VM | fail, 17 bugs, fixed, pass |
| O-13 | BugOS Switch (the Windows tool) and bringing files over | area | the helpers and the import on Linux; PowerShell only read | unit | fail, 22 bugs, fixed, pass; part not done, see below |
| O-14 | a network drive or a phone that does not answer | promise | a stand-in for a silent drive: every program, every page of Settings and what runs at sign-in | unit | fail B606, B630, B684, B723 to B740, fixed, pass |
| O-15 | every open window follows light, dark and contrast | promise | 31 states of the apps, switched while open | unit | fail B715, B741, fixed, pass |
| O-16 | speed | budget | Files with 10,000 files: 3.0 s before, 2.4 s now, hidden files on and off 2.2 s before, 0.1 s now; Settings 0.45 s with a silent network drive | manual | fail B728, B684, fixed, pass |

auto: `e2e` (a Playwright spec), `unit` (the repo's own test scripts) or `manual`. result: `pass`, `fail B003` or `skipped: why`.

O-01 to O-13 hold 543 of the 715 bugs. The others: 16 on the website, and 156 found while whole programs ran, in the real image, in the
virtual computer and while repairing.

## Not tested

- Real hardware. The computers here have no graphics card, sound card, Wi-Fi, Bluetooth or battery, and the virtual computer runs without
  KVM (every instruction is imitated). So not seen: games on a real graphics card, HDR and adaptive sync, Nvidia with Secure Boot (B037,
  B158, B388), sleep and wake up, a monitor that is unplugged, controllers, a fingerprint reader, a Bluetooth headset, a Wi-Fi network, a
  touchpad, a label printer, a full installation on a disk (B185). Their code ran against stand-ins. The "Beta" labels stay until the owner
  has seen these work.
- A real NAS and a real phone: a stand-in for a drive that does not answer took their place. KDE Connect with a phone, a real Android.
- Real accounts: OneDrive, Google Drive, Steam, Heroic, Lutris. A recording onto a disk that runs full while it goes on.
- BugOS Switch on Windows itself, and the warning that Windows shows for a program without a known maker. The review of
  windows-switch/BugOS-Switch.ps1, of what Switch takes along of a browser, and of the app for the Windows virtual machine stopped halfway:
  the model that did it refused to go on, by its own safety rules. Open leads: security.md, "Not checked".
- iso.yml and website-host.yml on GitHub: they publish, so they were read and tried in parts (the upload with the real lftp and OpenSSH).
- The voice of a screen reader (Orca): the names that it reads are tested in every window, how it sounds is not.
- Colour filters, inverted colours and the flash for a notification on a real screen: only their switches.
- The shell itself is not run by test_shell.py inside the finished image on GitHub, only on the host: five of its checks expect a computer without KDE or another Qt (C-04).
- Google's own client number for BugOS (rclone's shared one is being retired): needs an account of the owner.

## Result

Cases: 89 of the website (e2e, three times each) and 26 of the operating system (C-01 to C-06, V-01 to V-04, O-01 to O-16); 0 fail now, 0 skipped
Bugs (the counts `../forge-check/bugs.py` prints): 12 critical, 73 high, 347 medium, 304 low;
0 open, 736 fixed, 0 wontfix (21 of them from the round of 21 December; 715 new, B022 to B756).
`python3 ../forge-check/bugs.py forge-work/bugs.md`: exit 0.
The walk, round r2: 3 routes, 18 pages; findings left: 0 high, 0 medium, 0 low.
Slowest page: /nl.html at 1440 px, light: largest text or picture after 300 ms, nothing jumps (0), 367 kB in 10 requests; budget: the default; speed measured on the static files as served.
Screenshots: shotcheck.py r1 r2: the first 2400 px of 18 pages: 12 changed (the home pages, on purpose: B644 to B655, B661), 6 the same (404)
`python3 ../forge-check/walkcheck.py forge-work/test/walk.json`: exit 0.
Fixes you can see: changed.py on S01-home-390-light 36.40 %, S02-home-nl-390-dark 33.85 %, S01-home-1440-light 26.08 %: VISIBLE CHANGE; pictures in forge-work/test/shots/r1 (before) and r2 (after). What changed in BugOS itself shows after the next update.
