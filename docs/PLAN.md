# 🐞 The BugOS blueprint

> Explained as simply as possible. If Bugie doesn't get it, we write it again.

## What is BugOS?

BugOS is a free operating system for your computer, just like Windows.
It is made for **everyone**:

- 🐞 **Bugie** should be able to use it without help.
- 🎮 **Gamers** should be able to play well on it.
- 🛠️ **Developers** should enjoy working on it.

The most important idea: **BugOS can't break.**

## The choices we made together

| Topic | What we chose | Why, in plain words |
|---|---|---|
| Foundation | Fedora Atomic: its own system on Universal Blue's `kinoite-main` (plain Fedora Kinoite with codecs and drivers), just like Bazzite. The Nvidia version adds Universal Blue's Nvidia driver to it. | The system is made of "unbreakable glass". Every update is a complete new version. Something goes wrong? Then you pick the previous version when the computer starts. |
| Shell | Our own BugOS coat on the KDE engine | KDE already handles windows, Wi-Fi, Bluetooth and screens well. We make the start menu, the taskbar, the style and our own BugOS apps. |
| Look | Our own BugOS style, light or dark | Buttons are where you know them from Windows, but it looks different. You choose light or dark yourself. |
| Updates | Automatic by default, with a switch for "I'll do it myself" | Bugie doesn't have to do anything. Anyone who wants to choose can. |
| Programs | The BugOS Store, plus double-clicking downloads | Just like your phone, and also just like Windows. |
| Windows programs | Double-click an `.exe` and it starts through Wine | If it doesn't work, BugOS explains what you can use instead. |
| Gamers | Steam and Proton, game mode, controllers and Nvidia | Play without hassle. |
| Developers | Developer mode switch, containers, VS Code and programming languages | Everything is ready with one click, and Bugie never sees any of it. |
| Languages | English by default; our own screens in English and Dutch | Every other language can be added with translation files. KDE itself already speaks 50+ languages. English is international English until BugOS knows your language: if you leave 'English' in the installer and you are not in the US, `bugos-taal-standaard` gives day/month, a 24-hour clock and A4 (your own choice in Settings always wins). |
| Installing | USB stick, also next to Windows, plus a Windows switching program | Switching should be easy. |
| Computers | Normal PCs and laptops, Nvidia, old PCs (with light mode) | Light mode turns on by itself on slow computers. |
| Privacy | No account and no data collection | Your computer belongs to you. |
| License | PolyForm Noncommercial 1.0.0 (own work) | Free for everyone at home, at school and at non-profits; the source code stays open; no commercial use. Parts by others keep their own licenses ([NOTICE.md](../NOTICE.md)). |

## How is BugOS put together? (the house)

```
┌─────────────────────────────────────────────────────────┐
│  🐞 BugOS coat (ours)                                   │
│  Start menu · Taskbar · Style · BugOS Welcome · Store   │
│  Game mode · Developer mode · Light mode                │
│  Open .exe · Install .rpm/.deb · Updates button         │
│  Files (the file explorer, with big tiles)              │
├─────────────────────────────────────────────────────────┤
│  🧱 KDE Plasma (the engine)                             │
│  App windows · Wi-Fi · Bluetooth · Dolphin (advanced)   │
│  Disk management (KDE Partition Manager) · Sound        │
├─────────────────────────────────────────────────────────┤
│  🏠 Fedora Kinoite / kinoite-main (the foundation)      │
│  Drivers · Codecs (movies/music) · Nvidia · Updates     │
│  with an "undo button"                                  │
└─────────────────────────────────────────────────────────┘
```

## How does an update reach the user? (the bakery)

1. We change something in this repo.
2. GitHub bakes a new BugOS when we start it by hand, and by itself once a week (Monday night). Every time it first brings the base up to date with Fedora (`build_files/updates.sh`), so security updates come along, also when Universal Blue has not made a new base for weeks.
3. The user's computer fetches it in the background.
4. The next time the computer starts, the new version runs.
5. Problems? Then you pick the previous version in Settings, or in the start-up menu, and everything is back to how it was yesterday. The start-up menu (GRUB) is hidden: hold Shift or press Esc while the computer starts to see it. After a start that did not finish (nobody got to sign in), it shows by itself the next time. `bugos-boot-menu` sets this up once per BugOS version; Settings > Updates > "Show the start-up menu" shows it at every start instead (for people who also start Windows).

## What is already in it (version 0.5)

### Apps you can see

| App in the start menu | File | What it does |
|---|---|---|
| BugOS Welcome | `bugos-welcome` | The first screen: language, Wi-Fi, light or dark, updates, gaming or programming, and bringing back files from Windows. "I'm going to play games" really installs Steam: after "Let's go" the Store puts it in its install queue (`bugos-store --install`, progress under Downloads); without internet (or on a phone hotspot) `bugos-welcome --steam` waits and tries again at the next sign-in. Once installed, Steam starts silently in the tray to fetch its first update. |
| Settings | `bugos-settings` | Like Settings in Windows 11, but calmer: 11 groups in the sidebar (Home, Network and internet, Devices, Sound and notifications, Display and appearance, Power, Account and privacy, Time and language, Accessibility, Apps and gaming, Updates and system); a group with more pages shows them as sub-pages under it in the sidebar while it is open (Display and appearance: Display, Appearance, Taskbar). Home: quick toggles (Wi-Fi, Bluetooth, night light, dark) and the volume. Its own pages in plain words: Wi-Fi and internet (networks, connect with a password), Bluetooth (connect devices; Other devices: the battery of wired and 2.4 GHz mice, keyboards, headsets and controllers, from UPower), Mobile devices (beta: Phone Link through KDE Connect, see below), Printers and scanning (printers, queue, test page; a Scanners card lists USB and network scanners from SANE with a Scan button that opens the scanning app on that device), Sound (volume, which speaker), Display (brightness, night light, size, HDR with SDR brightness, adaptive sync), Power (power mode Best power efficiency, Balanced or Best performance through the power profiles D-Bus API (tuned-ppd), one backend `bugos_power.py` shared with the quick menu; battery with Battery health and Details (capacity, cycles, maker, chemistry from sysfs), Limit charging through UPower's charge threshold where the laptop supports it (no row otherwise); one warning line with Details when one of the last three sleeps failed, never reached low power or drained the battery; screen off, sleep, power button, closing the lid), Appearance (light/dark, background), Notifications (do not disturb, quiet during games, sound, test notification, priority notifications: calls with Discord's, reminders and chosen apps), Mouse and touchpad (speed, left-handed, scroll direction, tapping, double-click; a gaming mouse that ratbagd knows also gets DPI, polling rate, profile, buttons and DPI stages, saved to the mouse itself, and its battery in the card's heading), Accessibility (like Windows 11: Vision with large text, animation effects, large pointer and pointer colour, shake the mouse, magnifier, colour filters through KWin's colour blindness correction (grayscale from KWin 6.3) and Invert colours; Hearing with mono audio through WirePlumber, flash the screen for alerts (KWin's system bell effect) and Live captions from the Store; Keyboard and reading aloud with sticky, slow and bounce keys, mouse keys, the on-screen keyboard (Plasma Keyboard or Maliit as KWin's input method) and the screen reader, also Windows key + Ctrl + Enter; what the image or KWin cannot do is hidden and logged; `tools/test_accessibility.py`), Time and language (set the clock automatically or by hand, time zone, language), Sign-in options (name, change password, sign in without a password, lock screen), Family (beta: child accounts with screen time per weekday, a daily limit and allowed hours, enforced by the root `bugos-family.timer` over logind (warnings at 5 and 1 minutes, then lock, then sign out) and pam_time at sign-in; per-PC Family-safe DNS over TLS through a systemd-resolved drop-in (Cloudflare for Families, AdGuard Family, CleanBrowsing Family); changes through `bugos-family-root` and polkit; state in `/var/lib/bugos/family`; `tools/test_family.py`), Privacy and security (diagnostic data: not sent; the NetworkManager connectivity check switch; firewall, signed updates, Secure Boot and device encryption) with Firewall (the switch, each network connection's firewalld zone, Allowed incoming with Default rules from the shipped zone file and Added ones with Remove, Apps listening for connections with Allowed, Blocked or Local only, Restore defaults and Details from the journal; changes through `bugos-firewall-root` and polkit, `tools/test_firewall.py`) and Privacy details (every connection BugOS makes, to whom and when, from `/usr/share/bugos/privacy/connections.json`; `tools/test_privacy_connections.py` fails when code gets a host that is not listed), Default apps (internet, email, photos, music, videos, PDF, text, documents, spreadsheets and presentations including macro and template types; every type also offers "Get an app in the Store"), My apps (the same list as "My apps" in the Store, with Remove; "…" > Advanced options: Terminate, Repair through the Store queue and Reset, which moves the app's data to the trash), Gaming and coding (game mode with "Turn on with games", Recent games with game mode and HDR per game, "Let calls through" and what waits while you play, the performance overlay (Off, FPS, Basic, Detailed or Custom, its corner, Win+Alt+F), HDR in games, games in gamescope with a render size, launch options to copy and the gamescope add-on for Steam, "Ready for anti-cheat?", developer mode, light mode), Captures (Record what happened: instant replay in game mode or always, the last 15 s to 10 min kept in memory only, Win+Alt+G saves a clip and Win+Alt+R starts or stops a recording; game and app audio, microphone, frame rate, quality, cursor, video codec under Advanced, and the captures folder, `~/Videos/Captures`), Console mode (beta, a sub-page of Apps and gaming: Switch now, Display, HDR, Start in Console mode, Details; see GAME_MODE.md), Graphics card (upscaling: the FSR 4 upgrade on RDNA 3/4 or the DLSS upgrade on Nvidia for Steam games, with Restart Steam; performance tuning on AMD through LACT: power limit, fan curve, zero RPM and, behind Advanced, clock, voltage and memory offsets within what the driver reports, on Nvidia (nvidia driver, through NVML) power limit, fan curve (driver 520 and newer, cards with fans) and, behind Advanced, GPU and memory clock offsets; each change with a 15-second "Keep these settings?" and Reset to default; on Intel and nouveau the tuning section is hidden), Updates, Nearby sharing (beta: Off, My devices only or Everyone nearby, the save folder, this PC's name and its paired computers), About this computer, Troubleshoot (every troubleshooter with one fix each, see below; Save report… writes a redacted `bugos-report-YYYYMMDD-HHMM.tar.zst`), Advanced (every KDE settings module in plain groups with search: what BugOS already has opens its BugOS page, the rest opens on its own; `systemsettings` itself opens here). Search across everything: page names, every single setting ("Power · Battery", also rows behind Advanced and on sub-pages; opening one scrolls to it and highlights it) and every KDE module from Advanced, in English and Dutch, from `/usr/share/bugos/settings-index.json` (`tools/build-settings-index.py`; `tools/test_settings_search.py` fails when it is stale); the Start menu search finds the same settings. |
| Troubleshoot | `bugos-help` | Opens Settings > Updates and system > Troubleshoot (`bugos_troubleshoot.py`): internet, Wi-Fi, Bluetooth, sound, HDMI/DisplayPort audio that is switched off, a Bluetooth headset stuck in headset mode, a stuck or paused printer, storage, updates, slow startup ("Don't wait for the network" when nothing needs it), apps that keep crashing (Repair, Repair all apps), sleep (the same verdict as Settings > Power), app scaling and the graphics card. Every problem has one fix; details go to `journalctl -t bugos-troubleshoot`. `bugos-help --tekst` prints the results, `--report` saves the system report. |
| Backup | `bugos-backup` | Your files to a USB drive with one button, and back again. Nothing is ever thrown away. |
| Files from Windows | `bugos-switch` | "Bring everything from your old PC": brings back what BugOS Switch put on the USB drive: files, extra folders you picked (also from D:), bookmarks (straight into Firefox), the Firefox profile, wallpaper, settings, Wi-Fi names, network printers, your own fonts and e-mail (Thunderbird without passwords, Outlook files with an honest explanation). Files that stayed in OneDrive are named. Never a password, never overwrites. Everything it changes goes in a log (`~/.local/share/bugos/overstap/logboek.json`): **Undo everything** puts files in the trash and settings, Wi-Fi and printers back to how they were; a file you changed yourself afterwards stays. |
| Game mode on/off | `bugos-game-mode` | Full power, notifications muted (calls still get through, a setting) and the performance overlay (MangoHud: Off, FPS, Basic, Detailed or Custom, in a corner you choose; Win+Alt+F shows or hides it, `bugos-game-mode overlay`); update downloads, backups, file indexing and Night Light wait while you play, and the screen does not sleep. See docs/GAME_MODE.md. |
| Console mode (beta) | `bugos-console`, `zz-bugos-console.desktop` | A separate full-screen session with Steam's controller UI (`-gamepadui`) in gamescope, for controllers and TVs, like Game Mode on SteamOS and Bazzite. Opt-in and never the default session, and only there when Steam is installed: without Steam the page, its row under Gaming and coding, its search results and the Start menu entry are hidden (`TryExec`). Settings > Apps and gaming > **Console mode** (Switch now, Display, HDR beta, Start in Console mode, Details) and the Start menu entry **Console mode** (`bugos-settings --console-switch`) share one confirm dialog. Steam > Power > Switch to Desktop goes back; two failed starts go back by themselves with a notification. Needs Steam and the SDDM login screen. See [GAME_MODE.md](GAME_MODE.md#console-mode-beta). |
| Windows apps (beta) | `bugos-windows-vm`, `bugos_windows_vm.py` | For Windows programs that do not work with Wine or Proton: a real Windows (your own .iso) in a KVM virtual machine (libvirt), installed without questions, and its apps in Start as their own windows (FreeRDP RemoteApp), like WinApps. The *Virtual machine* part of Settings > Apps and gaming > **Windows apps**; hidden without hardware virtualization. A failed install, or a program on `needs-windows.txt`, offers **Run in Windows**. See [PROGRAMMAS.md](PROGRAMMAS.md#windows-apps-in-a-virtual-machine-beta). |
| Game in gamescope | `bugos-scope` | Steam launch option `bugos-scope -- %command%`: gamescope with the resolution, refresh rate, HDR and VRR of your screen, optionally rendering lower with FSR (render size in Settings > Gaming and coding, which also gives the launch options to paste in Steam from Flathub). |
| BugOS Store | `bugos-store` | 130 well-known, safe apps in 12 topics (no KDE look-alikes of BugOS's own apps), install with one click, and remove again in "My apps". Installing and removing go through one queue, like an app store: click Install on several apps and they take their turn one by one in the order you clicked (flatpak only ever runs once at a time); each app's button says where it is (Queued, Installing… 45%, Removing…, Failed with Try again) on its card, its page, the Windows-programs rows and My apps. "Installing 3 apps" at the bottom of the sidebar opens the Downloads list (running, queued, finished; Cancel, Try again, Clear finished). A queued app can be cancelled, and so can a running install. One failure never stops the rest. Close the Store while the queue works: it finishes the queue and then closes by itself (it stays open when something failed). Typing a name also searches every other app on Flathub, inside the Store; such an app first gets its own page (who makes it and whether Flathub verified that, for which age, how big, its website) before you install it. "My apps" lists every installed Flatpak app, and every app there can be removed (programs that are part of BugOS itself are not listed there; Firefox and Steam are Flatpaks now, so they can be removed too). The Store keeps Flathub's list fresh by itself (once a day, not on a metered connection) and opens .flatpakref files (the "Install" button on flathub.org) and flatpak+https:// and appstream:// links. Search also finds games: a Games group with a Proton chip (from ProtonDB reports) and an anti-cheat chip (from Are We Anti-Cheat Yet), built into the image as `/usr/share/bugos/games-compat.json.gz` by `build_files/games_compat.py` (the Store never looks anything up itself); a game's page has the facts and sources, and its button says View in Steam, or Get Steam through the install queue. The Games page lists games and launchers and then a Mods group (Limo, NOMM, r2modman, CurseForge, Modrinth App, Technic Launcher), which is also a topic under Explore; Vesktop (Discord with per-app audio in screen sharing, not made by Discord) sits next to Discord, which stays the default. Apps that are not on Flathub come straight from their maker (`bugos-store-direct`): signed apt/rpm-md repositories, or the latest GitHub release for a project like r2modman, checked against GitHub's SHA-256 digest of that one asset. KDE Discover is not in BugOS. |
| Start menu | `org.bugos.startmenu` | The Start button on the taskbar (the ladybug), by default. A greeting, a big search bar that finds apps, the pages of Settings and your files and folders (Beta; by name or by type, like "zip"), pinned apps, recent files, all apps by topic, and at the bottom Settings, Lock, Sign out, Restart and Shut down. Alt+F1 and the Windows key open it. Right-click an app (or the Menu key, Shift+F10, or hold it down) for that app's own menu, like Windows 11: Open, the app's own actions (Firefox: New private window), Pin to Start / Unpin, Pin to taskbar / Unpin (through `bugos-panel taakbalk`) and, for apps from the Store, Uninstall (opens the Store on that app, which asks first). Folders and files pinned from Files are tiles too (they open in Files or their app; right-click: Open, Unpin from Start). Prefer the KDE menu? Settings → Appearance → Taskbar. |
| Quick menu | `org.bugos.quickmenu` | Next to the system tray, by default. Big buttons for Wi-Fi, Bluetooth, game mode, dark, do not disturb and mute, plus sliders for volume and (on a laptop) brightness, and the battery. The arrow next to the volume slider (with more than one output) opens Sound output: speakers, headphones, a screen by its own name, Bluetooth and USB, read from `pw-dump`; a click runs `wpctl set-default` and frees streams that were moved by hand, so everything follows. More buttons can be added in edit mode (the pencil: unpin badges, "+ Add", drag or Ctrl+arrows to move, Done), each only when the computer supports it: Airplane mode, Mute mic, Power mode, Energy saver (laptops), Keep awake, Snip, Hotspot, Keyboard layout, Project, Accessibility and VPN; the pinned buttons and their order are `tiles` in `~/.config/bugos/snelmenu.json` (`bugos-start-data --zet tiles`). A failed action shows one short line in the menu (also under a list); the details go to the journal (`journalctl -t bugos-quickmenu`). The little arrow next to Wi-Fi and Bluetooth opens the matching page in Settings (for example to pick a Wi-Fi network); its right-click menu has "Wi-Fi and internet", "Sound settings" and "Open Settings". It is the one place for these things: while it is on the taskbar, the KDE tray applets it replaces (sound, network, Bluetooth, battery, brightness, display, input method, KDE Connect, weather, vaults) are switched off, and a few rarely needed tray icons (clipboard, printers...) are hidden behind the tray's arrow. What they did in the background keeps working (volume and brightness keys, Wi-Fi passwords, low-battery warnings). A KDE tray icon you set to "Always shown" yourself stays on, and turning the quick menu off brings everything back. With two or more keyboard layouts, the layout shows next to the clock, as in Windows 11. |
| Shutdown screen | `logout/Logout.qml` | The screen for Shut down, Restart or Sign out: big tiles for Sleep, Restart, Shut down (red), Sign out and a "Never mind" button. From the start menu it counts down 30 seconds and says so in plain words. It goes into Plasma's shell package and into the BugOS look-and-feel. |
| Set up the taskbar | `bugos-panel` | Puts the BugOS start menu and the quick menu on the taskbar (`standaard`: runs at every sign-in; the set-up steps run once each, also for people who already had a taskbar, and at the end it locks the taskbar and desktop), or turns one of the two on/off (`startmenu|snelmenu aan|uit|status`). The taskbar and desktop are locked with Plasma's own widget lock: no KDE edit mode by accident, and no KDE lines ("Configure…", "Add Widgets…", "Enter Edit Mode") in their right-click menus; BugOS adds its own lines (desktop: "Display settings" and "Change background"; clock: "Adjust date and time" and "Notification settings"). Every change `bugos-panel` makes lifts the lock for a moment. `bewerken aan|uit|status` is the deliberate door for advanced users: `aan` unlocks until `bewerken uit`, also after signing in again. `systeemvak rustig` hides the KDE tray icons and, when the quick menu is on the taskbar, switches off the KDE applets it replaces; `systeemvak alles` brings everything back. `taakbalk vastmaken|losmaken <app>.desktop` pins an app to the taskbar or unpins it (used by the start menu's right-click menu). "Off" puts the KDE menu back the way BugOS had set it up. |
| Files | `bugos-files` | The file explorer: big tiles with previews, your usual places and USB sticks on the left. Over the files stand the folder's name and only the buttons you can use (Beta, `bugos_files_bar.py`): New, Sort and "...", or Rename, Cut, Copy and Delete for what you chose, with Extract all for a zip. Downloads is in groups by date: Today, Yesterday, Last week... (Sort > Group by date does it in every folder, `bugos_files_groups.py`). A preview pane at the right (View > Preview pane) shows the file that you chose (`bugos_files_preview.py`), and View > File name extensions shows `.pdf` and `.txt` behind the names. Throwing away goes to the trash first (with Undo) on your own computer; on a USB stick or other drive it asks first and cannot be undone. Nothing is ever overwritten. **System drive** (Beta) opens like C: in Windows: Users (the home folders), Programs (apps installed for everyone, Flatpak's `/var/lib/flatpak/app`) and System (the real Linux root), a view in Files only (`bugos_files_drive.py`; the disk layout never changes); the path reads System drive / System / usr / share, Alt+Up climbs back to it, a typed path still works. **This computer**: all your drives with clear names and their own icons (System drive, Second drive, Third drive, USB stick, External drive, SD card, CD/DVD, Cloud: OneDrive, Network: ...) and how much space is left next to them, never in the name; a label you gave a drive stays, a label an installer gave it ('bugos', 'fedora', 'boot', 'NO NAME') does not; open with one click (also when locked: KDE asks for the password) and safely remove the whole stick. Per stick or drive (the '…' button): rename, check and repair, erase. A **new, empty drive**: 'Start using' (partition and format, like Disk Management in Windows); after that it is always there. A drive with an **old system** on it (an earlier BugOS, Fedora or other Linux) is one entry, 'Second drive (old system)', its start-up parts hidden: 'Open your old files' goes straight to the old home folder, and 'Erase and use as extra storage…' makes it one drive 'Data' that opens at sign-in, only when BugOS sees the old system and UEFI says the computer did not start from that drive. A drive whose top folder belongs to the administrator gets **Make it mine** (`/usr/libexec/bugos-drive-own`, administrator password). Everything else is in **Disks**. **Zoom** like the Windows Explorer: Ctrl + mouse wheel, Ctrl+Plus/Minus/0 or the slider under View > Icon size, from small to extra large tiles (and taller rows in the list and the columns); each view keeps its own size. Thumbnails are made for the screen's pixel ratio, so they stay sharp on a HiDPI screen. Right-click: **Pin to Start** for a folder, a file or an app (and **Pin to taskbar** for an app), the same lists as the start menu. Windows keys: Ctrl+L / Alt+D to type a path, Alt+Enter for Properties, Ctrl+N for a new window, F5, Alt+Up, F2. **Moving like Windows**: dragging moves on the same drive and copies to another drive (Ctrl copies, Shift moves), the cursor shows which and the folder under it lights up; folders in the sidebar and in the path at the top take drops too. A name that is already there asks Replace (old one to the trash) / Skip / Keep both, a folder onto a folder merges; Undo (Ctrl+Z) takes back a move or copy; right-click **Move to / Copy to**; right-click **Share** sends files to a phone or computer nearby (the Share picker, `bugos-nearby-share`); a big job shows the bytes and the time left. Tabs like Windows 11 (Beta): Ctrl+T, a middle click, 'Open in new tab'; what you extract opens in the same window, a tab or a new window (Settings > Multitasking). |
| Disks | `bugos-disks` | Disk management in plain words, like Disk Management in Windows but calmer: every drive with its model, size, kind, what is on it and its health (udisks; the full SMART report via `pkexec /usr/libexec/bugos-disk-health`), a bar of its partitions and free space, and per partition its filesystem, name, used and free space and where it is open. Open and close, rename, check and repair, make it mine, open at sign-in, format (exFAT, NTFS, ext4, btrfs), delete a partition, a new partition in free space, erase the whole drive, safely remove. The drive BugOS runs from can only be looked at; every change asks first (Enter = Cancel), checks again after the question and once more right before, after closing what was open. Replaces KDE Partition Manager, which is not in the image. |
| Task Manager | `bugos-task-manager` | Like Task Manager in Windows (Ctrl+Shift+Esc), but simpler: at the top, in plain words, how things are going (with a tip when it is busy), open programs with 'Close' (politely, and forced if it doesn't respond), performance with small graphs (processor with temperature, memory, disk, internet, graphics card with temperature) and programs that start with the computer on/off. You can't stop parts of BugOS itself by accident. An **Advanced** switch (top right, on by default, remembered) adds a sidebar with the Windows 11 views: Processes (grouped into apps, background and BugOS/system, sortable CPU, memory and disk per second, heat shading, search, right-click End task / End process tree / Set priority / Open file location / Go to details / Properties), Performance with a large 60-second graph per part (CPU with per-core view, memory composition, every disk, every network adapter, AMD and Nvidia graphics cards), App history, Users, Details with extra columns (threads, priority, RSS, private memory, disk, command line; column chooser) and Services (systemd of the computer and your own, Start/Stop/Restart with a question first; BugOS and system services are protected). Every five minutes a timer (`bugos-memory-log`) looks where the memory in use goes and stays silent while all is well; only when a lot belongs to no program (at least 4 GB and 10 % of all memory) or less than 10 % is available, it writes a warning to the journal (`journalctl --user -u bugos-memory-log`) with the parts (programs, files in memory, compressed swap, huge pages, kernel, graphics card, not accounted for) and the five biggest processes, at most every half hour while it lasts and once when it is back to normal, so a leak can still be traced after a restart; Task Manager itself does not show this. |
| Open drives | `bugos-open-drives` | After signing in, opens the drives inside the computer so they are always there (like D: in Windows). No password needed for administrators (polkit rule). A drive can be left closed with **Open at sign-in** in Disks (kept per drive in `~/.config/bugos/drives.json`). |
| Drive notifications | `bugos-drive-notify` | In the BugOS desktop: plug in a USB stick, an external drive or an SD card and a notification says so ("USB stick connected — 'Name' (16 GB)") with an **Open** button that opens it in Files (mounting it first through udisks; an encrypted drive asks for its password). One notification per stick, none for drives that were already there at sign-in, the live stick or drives inside the computer; pulling the stick out closes it. Watches udisks on the system bus; the logic is `bugos_drive_notify.py` (uses `bugos_drives`). Started at sign-in (autostart). Phones (MTP) are not drives and get no notification yet. |
| Sign in automatically | `bugos-login` | Sets the sign-in screen (SDDM) to 'sign in automatically' for one user, or turns it off again. One user per computer: the last choice counts, also against someone else's Start in Console mode. Settings calls it through pkexec; KDE asks for your password once (polkit action org.bugos.login). |
| Change the clock | `bugos-tijd` | Automatic time on or off, the time zone and the clock by hand, for Settings > Time and language. Settings calls it through pkexec, so the password window gives a plain Dutch reason (polkit action org.bugos.tijd) instead of systemd's English sentence. |
| More apps, Dolphin | (KDE) | KDE programs with a simple BugOS name. Dolphin is the file explorer for advanced users. |

### What happens in the background

| Part | File | What it does |
|---|---|---|
| Windows programs | `bugos-exe`, Settings > Apps and gaming > Windows apps | Double-click an `.exe` and it starts through Wine. If there is a better version in the Store, that is offered first. Install, open and uninstall them on the Windows apps page. |
| Downloads from websites | `bugos-package` | Double-click an `.rpm` or `.deb`: it first looks in the Store, otherwise it installs it safely in a little box. |
| Updates | `bugos-updates` | Automatic or by yourself; update now or go back to the previous version. |
| Start-up menu | `bugos-boot-menu` | Hides the GRUB menu (Fedora's `menu_auto_hide=2` in grubenv, plus a block in `/boot/grub2/custom.cfg` for bootupd's static config, which has no auto-hide code of its own). Shift or Esc shows it; after a failed start it shows by itself (`grub-boot-success.timer` marks a start as good two minutes after signing in). Runs once per BugOS version (`bugos-boot-menu.service`, marker in `/var/lib/bugos`). `bugos-updates startup-menu aan|uit` (the switch in Settings > Updates) shows it at every start, or hides it again. |
| Update notification | `bugos-updatecheck` | With "update myself" you get a notification once a day with an "Update now" button. It waits for you, also under the bell, in a service of its own (`bugos-update-question.service`); the check of the next day puts a new one in its place. |
| Developer mode | `bugos-developer` | VS Code, containers and a dev box with programming languages. |
| Light mode | `bugos-light-mode` | Turns off the heavy effects on old PCs by itself. |
| Graphics card tuning | `bugos-gpu-root`, `bugos-gpu-guard.service` | The root side of Settings > Graphics card (pkexec, polkit `org.bugos.gpu.*`): checks every value against the driver's range, then sends it to LACT's daemon (`lactd`, from a pinned RPM, off until something is tuned) and keeps it in `/var/lib/bugos/gpu/state.json`, with the card's PCI ids (another card in the slot starts clean); Reset puts the driver defaults back and turns lactd off again. Turning on advanced tuning adds the amdgpu overdrive kernel argument (rpm-ostree). After a crash or power cut with tuning active, the boot guard resets to the defaults before lactd starts and `bugos-gpu-notice` says so once. `bugos.gpu=default` on the kernel command line keeps lactd off. On Nvidia, a read-only `probe` (polkit `org.bugos.gpu.probe`, no password for the person at the computer) starts lactd for a moment to read NVML's limits and keeps them in `/var/lib/bugos/gpu/nvml.json` until the driver version changes. One journal line per change (`journalctl -t bugos-gpu`). |
| Console mode switching | `bugos-console`, `bugos-console-root`, `os-session-select`, `bugos-console-*` user units | Switches between the desktop and Console mode with a one-shot SDDM sign-in (`/etc/sddm.conf.d/zz-bugos-session.conf`, polkit `org.bugos.console.session`), lets Flatpak Steam's Switch to Desktop and power menu reach the host through a request file (`bugos-console-bridge.path`), resets HDR and colour properties after gamescope, pauses updates while Console mode is on, and falls back to the desktop after two short sessions. Vendored ChimeraOS gamescope-session scripts (MIT, see NOTICE.md). Journal tag `bugos-console`. |
| Captures | `bugos-captures`, `bugos-captures.service` | The service behind Settings > Captures (D-Bus `org.bugos.Captures`, a user service started on demand and while instant replay is on): runs gpu-screen-recorder through the screen-cast portal (KDE's screen chooser asks once, then a restore token), keeps the replay buffer in memory only, pauses it on battery unless allowed and stops it before sleep. Win+Alt+G saves a clip, Win+Alt+R starts or stops a recording (tray icon with the time); "Clip saved" gets through do not disturb. Task Manager shows it as background "Captures". Command line, buffer size and version go to the journal (`journalctl -t bugos-captures`). |
| Sleep log | `bugos-sleep-log` (systemd system-sleep hook, `bugos_sleep.py`) | Records every suspend and hibernate: failed (`/sys/power/suspend_stats`), shallow (s2idle without hardware sleep residency: `total_hw_sleep`, Intel SLP_S0 or AMD `s0ix_stats`) or drain on battery (over 3 %/h on s2idle, 1.5 %/h on deep, after at least an hour). One line per sleep in `journalctl -t bugos-sleep`, the last 20 in `/var/lib/bugos/sleep-history.json`; notes once in the journal when battery health drops below 80 %. After waking up it also has UPower write the charge limit again when the firmware forgot it. Always exits 0, so it never blocks sleep. |
| Reset this PC | `bugos-reset`, `bugos-reset.service`, `bugos_reset.py` | Settings > Updates > Recovery (beta): a clean BugOS without an installation USB. `schedule` (pkexec, polkit `org.bugos.reset`, always asks) removes packages added with rpm-ostree, writes `/var/lib/bugos-reset/pending` and restarts; `run` does the work early in that start, before anything writes to `/var`: removes the other versions, makes `/etc` the same as `/usr/etc` (keeps fstab, crypttab, machine-id, vconsole.conf, default/grub, kernel/cmdline), empties `/var` with the home partition and restarts. Partitions, Windows and other drives are not touched. No account is left, so the sign-in screen first makes one. Log: `/var/log/bugos-reset.log`; `tools/test_reset.py`, `.github/workflows/reset-test.yml`. |
| Troubleshoot helper | `bugos-troubleshoot-root` | The root side of Troubleshoot and app repair (pkexec, polkit `org.bugos.troubleshoot.*`, `org.bugos.apps.repair`): turn off NetworkManager-wait-online, repair the system Flatpak installation, read the system journal for the report, clear print queues and resume printers (`org.bugos.printers.clear-queue` and `.resume`). Network mounts that keep the wait come from `bugos_network_mounts` (fstab, what is mounted, units an administrator added). |
| Office fonts | `build_files/packages.txt` | Carlito and Caladea (metric-compatible with Calibri and Cambria) next to the Liberation fonts (Arial, Times New Roman, Courier New), so Office documents keep their line breaks and page count; fontconfig's own metric aliases map the names. |
| Connectivity | `lib.sh` (`bugos_online`) | Updates, the update check, the browser, Welcome and Settings count NetworkManager's "unknown" with a default route as online, so turning off connectivity checks (Privacy and security) never stops updates. |
| First start | `bugos-first-boot` | Sets up Flathub for the Store, and the apps in `standaard-apps.txt` as normal Flatpak apps (so you can remove them). Since 2026-12 that list is empty: photos, PDFs, text and sums open in BugOS's own apps. No internet yet? It tries again later (every 5 minutes, and a timer). An app you removed yourself never comes back by itself. |
| Move apps | `bugos-verhuis-apps` | At sign-in, once: moves the old Firefox profile (`~/.mozilla/firefox`) and Steam folder with your games (`~/.local/share/Steam`) to the Firefox and Steam apps, so an update to Flatpak loses nothing. Instant (same disk), a link stays at the old place, and it never merges with or overwrites what the new app already has. |
| Translations | `translations/*.json` | Any language can be added without writing code (see [TRANSLATING.md](TRANSLATING.md)). |
| Style | `look-and-feel`, `color-schemes`, `bugos_ui.py` | Taskbar at the bottom, BugOS colors for light and dark, the fonts, the logo, the "Stip" background, the boot, sign-in and lock screens, and pinned favorites in the start menu. All BugOS apps use the same design (`bugos_ui.py`). See [BRAND.md](BRAND.md). The window title bars: BugOS's own KWin decoration (`org.bugos.decoration`, see [STANDALONE.md](STANDALONE.md): one 38 px bar in the window colour, four round corners, BugOS line icons as buttons, red behind close; on the left the app's icon and then the title, like Windows 11; a 1 px line under the bar for other apps only, none for BugOS's apps, whose own header row continues the window surface; BugOS's apps leave their own name out of the title (`Documents`, not `Documents - Files`). The older Aurorae themes, listed as "BugOS classic", and Breeze are the fallbacks). Alt+Tab: BugOS's own window switcher with a card per window. Overview: BugOS's own (all windows side by side with search; Meta+W, Meta+Tab, four fingers up). Snap Assist (beta): snap a window to a half or a quarter and the free part shows the other windows to snap next to it, like Windows 11 (a KWin effect, Settings > Updates and system > Multitasking). |

### For Windows (`windows-switch/`)

**BugOS Switch** (the Windows app that helps you switch) has the same look as BugOS (dark sidebar with the steps, red buttons) and works in four steps:

1. Check: can this PC run BugOS? It looks at 64-bit, memory, UEFI, space, BitLocker and Nvidia.
2. Take along: documents, photos, music, videos, desktop, downloads, bookmarks and background go to a USB drive, plus other folders you pick (also on D:), your own fonts, Thunderbird (without passwords) and Outlook files. Before copying it says how much goes along and whether it fits, asks about files that are only in OneDrive (download first, or leave them), and warns about files of 4 GB or more on a FAT32 drive.
3. Make room: Windows is made smaller, so BugOS fits next to it.
4. Make the USB stick: BugOS is downloaded automatically (the right version for your graphics card), checked and put on the USB stick. The stick stays usable in Windows (like Ventoy): one normal exFAT drive called BUGOS with BugOS on it and the rest free for your own files, plus a small hidden boot part (FAT32, type EF). The Switch reads the ISO itself (it has no Joliet names and a file over 4 GB) and changes grub.cfg to `root=live:LABEL=BUGOS`. Only an ISO with the mark `bugos.stick=2` (its initrd reads exFAT, `iso_live/src/build.sh`) goes this way; an older ISO is written raw, the old way. **Make stick normal again** turns any stick (also one from the old way) back into one empty drive.

All heavy work runs next to the window (a runspace, or a hidden administrator task that writes its progress to a file), so the window never says "Not responding": the bar moves, the text says what happens, and Back/Next wait. `-Taak Zelftest` (in `windows-switch.yml`) checks this on a real Windows computer, with a test ISO (`tools/switch_test_iso.py`) and a fake USB stick (a VHD).

### The bakery (`.github/workflows/`)

| Workflow | What it does |
|---|---|
| `build.yml` | Builds BugOS (normal and Nvidia), by hand and once a week by itself. |
| `iso.yml` | Makes a USB stick (ISO) on request. By default that is the "try first" stick with the new installer. On request it puts the ISO in pieces of less than 2 GB in a GitHub Release. |
| `windows-switch.yml` | Checks the Windows program on a real Windows computer and packs it. With a version tag (like `v0.2`) it turns it into a download. |
| `website.yml` | Puts the website (`website/`) online through GitHub Pages. Set to manual for now. |
| `website-host.yml` | Builds the website for a normal web host (shared hosting): a zip to upload by hand, or straight to the host over FTPS/SFTP. See [WEBSITE.md](WEBSITE.md). |

## The roadmap

### Phase 1: Foundation ✅
- [x] Plan on paper
- [x] BugOS is built automatically, in a normal and an Nvidia version
- [x] An ISO for the USB stick on request
- [x] The first BugOS parts of our own

### Phase 2: Our own coat ✅
- [x] **BugOS Settings** with big tiles and a search bar
- [x] An update notification for people who choose "myself"
- [x] **BugOS Store** in our own style, with safe and tested apps up front
- [x] Pinned favorites in the start menu
- [x] **Our own start menu**, on the taskbar by default (the KDE menu can still be chosen in Settings)
- [x] **Quick menu** in BugOS style, next to the system tray by default

### Phase 3: Switching ✅ (signing is waiting on the manager)
- [x] **Windows switch**: PC check, take files along, make room, download BugOS and write the USB stick
- [x] In BugOS: bring back the files from Windows with one button
- [x] **"Try first" USB stick** with the new installer (Anaconda WebUI). It asks few questions, warns about BitLocker and explains the blue key screen for Nvidia.
- [x] **The stick is BugOS**: you try BugOS itself from the stick. The installer then downloads exactly that version from GitHub (so the ISO is about half the size); a stick with "offline" on in `iso.yml` carries BugOS itself and installs without internet. No more Aurora or Fedora names or logos on the stick, in the installer and in the installed system (welcome screen, terminal, sign-in screen, "About this system", start menu, store). The stick starts in English; you choose your language, keyboard and time zone in the installer (the date and time page is no longer hidden).
- [x] A download place for the ISO: GitHub Releases, in pieces of less than 2 GB. BugOS Switch glues them back together by itself.
- [x] **Signed updates** (2026-11-17): GitHub signs every BugOS with cosign (classic `.sig` format, which rpm-ostree reads); `etc/pki/containers/bugos.pub` is in BugOS, so PCs only install an update with that signature. The packages on GitHub are public, so every BugOS PC can fetch updates without signing in. See docs/ONDERTEKENEN.md.
- [ ] **Sign the Windows program**, so Windows doesn't show a warning. This normally costs money (a certificate). For open-source projects it can be free through [SignPath Foundation](https://signpath.org). The owner of the repo has to apply, so **this is a task for the manager**.

### Phase 4: Polishing ✅ (except for the manager's items)
- [x] Help app "Something is not working"
- [x] Backup with one button
- [x] Translating without programming (little dictionaries per language)
- [x] Our own website with a download button (ready, but not online yet)
- [ ] Find volunteers for translations (**manager**)
- [ ] Our own domain name for the website (**manager**)

### Phase 5: New design ✅
- [x] **New logo**: a ladybug made of simple shapes, in color, in one color and as an app icon
- [x] **New background "Stip"**, light and dark
- [x] **Brand style** on paper: logo, colors, fonts, shapes and how we talk ([BRAND.md](BRAND.md))
- [x] **All BugOS apps** redesigned, in light and dark: Welcome, Settings, Store, Something is not working, Backup, Files from Windows and the "try first" stick
- [x] **Desktop**: new colors, our own fonts, start menu and quick menu, boot screen, sign-in and lock screen, boot logo
- [x] **New website** with real screenshots, a try-it-yourself for "back to yesterday" and a light/dark switch
- [x] **BugOS Switch** (Windows) in the new style, sharp on 125% and 150% screens
- [x] **Premium round:** our own BugOS line icons, calmer apps (only problems get color), and a website that tells the story: why a ladybug, the Bugie test and a day at home

### For the manager: what is needed to hand out BugOS
- [ ] Make the **repo** and the **packages** (`bugos`, `bugos-nvidia`) **public**. Without that:
  - BugOS Switch can't download BugOS,
  - and installed computers get no updates.
  - (Installing from the "try first" stick does work: BugOS itself is on the stick.)
- [ ] In **Settings**, set the default branch to `main`. Then the weekly build (with security updates) runs on `main`.
- [x] A new **base for BugOS for Nvidia**. Universal Blue stopped `kinoite-nvidia` on 7 November 2026. BugOS for Nvidia now has
  the same base as BugOS itself (`kinoite-main`), and every build adds Universal Blue's Nvidia driver with the kernel it is made
  for (`akmods-nvidia-open`, made every day). The same cards work as before: GTX 16, RTX 20 and newer.
- [ ] Try that version on a **real computer with an Nvidia card**, with Secure Boot on (`docs/TESTING.md`). It went to
  `main` on 30 December 2026 as the owner decided; no test on a real computer is written down yet.
- [ ] Move to **Fedora 45** (updates until 8 December 2027). On `main` since 30 December 2026. The trial build and the
  update test (from 2026.12.30, back, and again) passed. Still to do on a real computer: the check in `docs/TESTING.md`,
  also with an NVIDIA card (picture, sleep, games, Secure Boot), which a virtual computer cannot show.
  Seen in the update test: after going back to Fedora 44, `bootloader-update.service` of the old version fails once per
  start; the old version starts and works. The log does not say why; the older bootupd (0.3.2) reading what the newer one
  (0.4.1) wrote is the likely cause. In Fedora 45 itself only `mcelog` fails, as it did before (it does not know every
  processor).
- [ ] Signing through SignPath, volunteers and a domain name (see above).

### Next: testing on real computers
- [x] **Switched to English, new base `kinoite-main`:** the docs and the default language are English, "oma" is "Bugie". Tested 2026-11-10 in a VM (QEMU, UEFI): the stick boots, BugOS installs, signs in and runs.
- [x] **The stick installs BugOS** (tested 2026-11-10 in a VM with `tools/iso-local.sh`). Found and fixed: Fedora's KDE installer profile hid the Account and Date-and-time pages, so after installing there was no user and the clock was on New York time (now `hidden_webui_pages =` empty, plus `bugos-user-check.service` as a safety net). Fixed since then (`iso_live/src`): the time zone is guessed from the chosen language (the "Automatically set timezone" box is unticked and hidden); "Set the clock automatically" (NTP) stays ticked on purpose, so chronyd keeps the clock of the installed BugOS right; copying shows real progress; the installer speaks plain English from the first page and plain Dutch on "Share the disk" and "Make room"; a calm "The installer is starting" notice covers the minute or two before the installer appears; the stick's clock is 24-hour with year-first dates. `tools/test_native_installer.py --beeld` checks the built live image.
- [x] **Native BugOS pages instead of KDE's, tested in a VM (2026-11-12 to 2026-11-16).** Merged on `feat/local-vm`:
  the shell (taskbar and desktop locked, BugOS right-click lines), the Store without KDE Discover (all of Flathub inside
  the Store), Task Manager Details, "What takes up the most space" in Files, native account, network, sound, display
  and printer pages, installer polish (Dutch wording, "the installer is starting", 24-hour clock on the stick).
  Two testers walked through the installed system in VirtualBox; their 42 findings were fixed (dark-mode dialogs,
  quick-menu arrows, start-menu height, Settings at half-screen width, and more). Also removed: Partition Manager and
  the Xwayland Video Bridge tray icon (owner's choice). Local build is now about 20 minutes (see TESTING.md).
- [x] **Test the apps area in the VM** (2026-11-23, VirtualBox, build of 2026-11-17, with a virtual USB stick made by the
  kernel's USB gadget, so BugOS saw a real `usb` drive). Works: the Store (search in the list and in all of Flathub, an
  app page from Flathub, install without a password, open, remove with Cancel as the safe default); Backup to a FAT32
  stick and Restore (a deleted file comes back, a newer file on the computer is kept); a Notepad++ `.exe` (Wine set-up,
  installer, start menu entry, and "BugOS already has KWrite" for the real file name); a `.deb` (galculator: in its box,
  in the start menu, starts). Fixed: the first Wine set-up took over 3 minutes while the notice said "a minute" and
  vanished (now it stays and counts the minutes); "KWrite (Teksteditor)" in English; `.deb` programs were called
  "… (on bugos-ubuntu)" in the start menu; an older `.deb` over a newer version failed. Fixed afterwards: B008 (Backup now
  sees an empty stick and offers "Set up") and B009 ("My apps" opened scrolled down), see `forge-work/bugs.md`.
- [ ] Try the "try first" stick on a real PC
- [x] Start menu and quick menu by default (tested outside Plasma: tools/qml-test.py, tools/test_start_data.py, tools/test_logout.py)
- [ ] Check the start menu, quick menu and shutdown screen on a real PC (Windows key, picking Wi-Fi, shutting down) — see TESTING.md
- [x] Desktop photos from the real screen: the website's hero, start menu, quick menu, Settings and Store images are screenshots of a real BugOS install in a VM (2880x1800 at 200%). `tools/website/og.py` makes og.png and the README banner from the site itself.
- [ ] Try BugOS Switch on a real Windows PC (steps 3 and 4 on a spare PC first)
- [ ] **Start-up menu hidden on a real PC** (2026-12-13, after the owner saw the GRUB menu at every start): no menu; Shift or Esc while starting shows it, with an older BugOS and Windows on a second disk in it; after pulling the plug before signing in, the next start shows the menu by itself; Settings > Updates > "Show the start-up menu" on and off. See TESTING.md
- [ ] **Window previews on the taskbar (beta)** (2026-12-13, "ik krijg ook geen preview als ik erover hover"): hover an
  open app: a card per window with a live picture, click to switch, close button and middle click to close (KWin
  streams each window over PipeWire through `zkde_screencast_unstable_v1`, kpipewire's `PipeWireSourceItem` and
  libtaskmanager's `ScreencastingRequest`, as Plasma's task manager; a stream lives only while its card is on screen).
  Without kpipewire, or when KWin starts no stream for three windows, the cards show the app icon and the journal says
  why once. Built and tested outside KWin with stand-ins for the stream (`tools/test_taskbar.py`,
  `tools/test_shell.py`); check on a real PC, see TESTING.md
- [ ] **Console mode (beta) on the owner's PC** (gaming phase 2; built and tested with fake programs only: `tools/test_console_mode.sh`, `tools/test_console_settings.py`): 20 round trips between the desktop and Console mode without a loop, colours right on the desktop after leaving with HDR on, suspend and resume inside the session, Flatpak Steam's Switch to Desktop and power menu, and an Nvidia PC (beta). See TESTING.md
- [ ] **Phone Link and Nearby sharing (beta) with a real phone and a second PC** (2026-12-17; built and tested
  against a fake kdeconnectd only: `tools/test_phone_link.py`): pair an Android phone, its notifications, files both
  ways, shared clipboard, Ring, Browse phone files, the firewall rule on a home and a public network, Share from Files
  to a second BugOS or KDE PC. See TESTING.md
- [ ] **Advanced scaling (beta)** (wave 6): Settings > Display > Advanced scaling, "Fix scaling for apps" (KWin's XwaylandClientsScale) and the text size of Windows programs (Wine LogPixels, Automatic follows the scale); per Windows program a High DPI scaling override (Image File Execution Options dpiAwareness) in Apps > Advanced options (`bugos_app_scaling.py`, applied at once and before a Windows program starts; `tools/test_app_scaling.py`). No Qt5/GTK scale variables: both follow the Wayland scale themselves, and QT_SCALE_FACTOR/GDK_SCALE would scale twice. Check at 125-150 % on the owner's 5120x2160 screen, see TESTING.md
- [ ] **Contrast themes (beta)** (wave 6): Aquatic, Desert, Dusk and Night sky, every pair WCAG AAA (7:1), as KDE colour schemes (`BugOSContrast*`), Kvantum styles, the BugOS apps' palette and the shell's Design.qml (`tools/design/make_contrast.py`, `tools/test_contrast_themes.py`); Settings > Easier to see > Contrast themes with previews and Apply, shortcut Alt+Shift+PrtSc (`bugos-contrast.desktop`). Check on a real PC, see TESTING.md
- [ ] **Open with chooser** (wave 6): a Windows 11-style "How do you want to open this file?" chooser (`bugos_open_with.py`): Keep using this app / Other options, More apps, Look for an app in the Store, Always / Just once; in Files once on the first open after a second app for the type is installed and from Open with > Choose another app, in Settings > Default apps, and as the AppChooser portal for Flatpak apps (`bugos_kiezer_portal.py`, kde-portals.conf falls back to KDE). Defaults go to `~/.config/mimeapps.list`. `tools/test_open_with.py`, `tools/test_kiezer.py`. Check on a real PC, see TESTING.md
- [x] **Accessible names** (wave 6): every control in the BugOS apps and Settings has an accessible name and role, and every clickable MouseArea in the shell QML is named or ignored (`tools/test_accessible_names.py`, in CI). Orca walk-through on a real PC still to do, see TESTING.md
- [ ] **Accessibility on the sign-in and lock screen (beta)**: a button with large text, high contrast and an on-screen keyboard, remembered for the next time (`tools/test_sddm_thema.py`, `tools/test_lockscreen.py`). Not seen on a real PC yet, see TESTING.md. The sign-in screen also has a screen reader (`bugos-signin-reader`), tried with a real Orca on a build computer without sound
- [ ] **Sharp and quick on a 5120x2160 screen** (same day): boot screen at the screen's own resolution (no blurry logo that jumps), sign-in screen, lock screen and the taskbar's icons sharp at 125 % and 150 %. See TESTING.md
- [ ] **Fingerprint sign-in (beta) with a real reader** (built and tested against a fake fprintd only: `tools/test_fingerprint.py`): Settings > Account and privacy > Sign-in options > Fingerprint > Set up enrolls a finger with live progress; the lock screen unlocks with the finger while the password still works; sudo and the password window accept the finger; the password window takes the finger or the password, whichever comes first (type the password while it asks for the finger: allowed within a second, and the next window lights the reader again); `authselect current` on the image lists with-fingerprint; the sign-in screen after a restart still asks for the password (by design: it unlocks the keyring)
- [ ] **App permissions (beta) with real portals** (tested with a fake flatpak only: `tools/test_app_permissions.py`): turn Camera off for a Flatpak browser and a website cannot open the camera; Files outside the app off takes effect after the app restarts; Apps > app > Permissions shows the same switches
- [ ] **Store: search by Windows names**: typing Word, Photoshop, Notepad, WinRAR, iTunes and Outlook shows the BugOS or Flathub app with an "Instead of" chip; BugOS's own apps open directly
- [ ] **Quiet during games and movies works in the BugOS shell** (2026-12-17): the shell's notification server now
  honours Plasma's `WhenFullscreen`, using the taskbar's fullscreen detection (a fullscreen window that is visible and
  has a size): popups wait in the notification centre, critical ones and (with game mode's Let calls through) calls
  still show, and one summary card follows. Tested outside KWin (`shell/test/meldingen_test.cpp`, `tools/test_shell.py`);
  check in a real game, see TESTING.md
- [ ] **Headset controls (beta)** (2026-12-17): Settings > Devices > Headset through HeadsetControl (battery, sidetone,
  chat mix, turn off automatically, equalizer preset, lights), only the controls the headset has; `headsetcontrol` and
  its udev rules are in the image. Tested with a fake headsetcontrol (`tools/test_headset.py`); check with a real
  headset, see TESTING.md
- [ ] **Lighting (beta)** (2026-12-17): Settings > Devices > Lighting like Windows 11 Dynamic Lighting, through
  OpenRGB's SDK server (`bugos-openrgb.service`, a user service on 127.0.0.1, off until you turn Lighting on): on/off,
  brightness, effect, colour or the accent colour, and a switch per device. `bugos-lighting.service` runs beside it and
  sets your lighting once the server has found the devices, and again when its list changes. `openrgb` and `openrgb-udev-rules` are in
  the image; `61-bugos-smbus.rules` keeps the memory and motherboard buses (SMBus) and `/dev/port` root's, and turning
  Lighting on gives the SMBus to the person at the computer after an administrator's password
  (`bugos-lighting-root smbus-on`, `/etc/bugos/lighting-smbus`). Tested with a fake SDK server (`tools/test_lighting.py`); check on the owner's K95 and Basilisk, see
  TESTING.md
- [ ] **Battery usage per app (beta)** (2026-12-17): Settings > Power > Battery usage on laptops, last 24 hours or 7
  days, an estimate from a 5-minute sampler (`bugos-battery-usage.timer`: CPU time and GPU time per app, shared over
  the battery's drain). Tested with fake /sys, /proc and cgroups (`tools/test_battery_usage.py`); check on a laptop,
  see TESTING.md
- [ ] **Non-Steam games in Console mode (beta)** (gaming 3): Settings > Apps and gaming > Console mode > "Add my other
  games to Steam" writes Heroic (Epic, GOG, Amazon, sideloaded), Lutris, Flatpak games and BugOS's Windows games as
  non-Steam shortcuts into every Steam account's `shortcuts.vdf` (`bugos_steam_shortcuts.py`, a tested binary VDF
  reader and writer), only while Steam is closed (a change while it runs is done a few seconds after it closes, by
  `bugos-steam-shortcuts-wait.service`), with local artwork only and your own shortcuts left as they are.
  Flatpak Steam starts them through a request folder a user path unit hands to the host (`bugos-steam-games.path`), so
  Steam never gets `org.freedesktop.Flatpak`. Tested with fake folders and a fake Steam (`tools/test_steam_shortcuts.py`);
  check with the owner's Steam, see TESTING.md
- [ ] **Controllers (beta)** (gaming 3): Settings > Devices > Controllers lists connected and paired controllers with
  their battery (evdev, BlueZ, UPower; Steam Input's virtual pads hidden), a button and stick test, Vibrate where the
  pad has force feedback, and Pair a controller (`bugos_controllers.py`, `tools/test_controllers.py`). Not shown on a
  PC without input devices or a gamepad driver. Check with real controllers, see TESTING.md
- [ ] **Controller overlay (beta)** (gaming 3): the Guide button (press, or hold in Settings) opens a BugOS overlay over
  a game, like the Xbox Game Bar's guide: the time and battery, Volume, Brightness where supported, Save clip,
  Screenshot (`TakeScreenshot` in bugos-captures), Game mode and Close game, moved with the D-pad, A and B. The shell
  reads the controllers through evdev (`shell/src/gamepads.cpp`; joystick nodes are the user's through systemd's
  uaccess rules) and takes them with EVIOCGRAB only while the overlay is open. Never with Steam or a Steam game in
  front, never in Console mode (registered as `controllers-overlay-steam`). Tested with fake devices
  (`shell/test/gamepads_test.cpp`, `tools/test_shell.py`); check on the owner's PC, see TESTING.md

- [ ] **Game mode with games (beta)** (2026-12-18): `bugos-game-watch.service` (a user service, `bugos_game_profiles.py`)
  sees a game start and end the way the launchers mark it (SteamAppId/SteamGameId and Steam's
  `app-steam-app<id>-<n>.scope`, Heroic, Lutris, umu-run, gamemoded's clients) and turns game mode on and off for it;
  per game in Settings > Gaming and coding > Recent games: Automatic (follows Turn on with games), Always on or Off.
  Woken by the user manager's unit signals and gamemoded, otherwise a light look at /proc (3 s while a launcher runs,
  30 s otherwise, each process read once). Tested with a fake /proc, a fake bugos-game-mode and the watcher on a
  private bus (`tools/test_game_profiles.py`); check with Steam and Proton games, see TESTING.md
- [ ] **HDR per game (beta)** (2026-12-18): in the same list, HDR Default, On or Off per game, applied through
  kscreen-doctor (HDR with wide colour gamut, as Display) when the game starts and put back when it ends (not when you
  changed it meanwhile); hidden without an HDR screen; the dependency lines on Display > HDR and HDR in games. Tested
  with a fake kscreen-doctor; check on the 5120x2160 HDR OLED, see TESTING.md
- [ ] **Priority notifications and Discord calls (beta)** (2026-12-18): Settings > Notifications > Priority notifications
  like Windows' "Set priority notifications": Incoming calls (`[DoNotDisturb] BugOSPriorityCalls`, on), Reminders
  (`BugOSPriorityReminders`, on) and chosen apps (Plasma's `ShowPopupsInDndMode`). The shell counts Discord's ringing
  call (desktop entry `com.discordapp.Discord` or `discord`, or the app name, with a call in its title or text) as
  `call.incoming`; while game mode is on its own Let calls through decides. Tested in `shell/test/meldingen_test.cpp`;
  check with a real Discord call, see TESTING.md
- [ ] **Snap Assist (beta)** (2026-12-19, "als je een venster een kant van het scherm geeft wil ik dat je de overige
  secties venster keuze krijgt"): snap a window to a half (drag to an edge, or Meta+Left/Right) or a quarter (a corner)
  and the free part of that screen shows a card with a live picture of every other window of this desktop (minimized
  ones too, most recently used first); click one, or arrows and Enter, and KWin puts it in the free tile
  (`Tile.manage`, what Meta+arrow does); a quarter layout then fills one part after another. Escape, a click outside
  the cards, another window becoming active or a window going fullscreen dismisses it; it never shows over a
  fullscreen window, for a window that is not active or just opened, or right after a desktop or screen change. A KWin
  effect in QML (`/usr/share/kwin/effects/bugos_snapassist`, `[Plugins] bugos_snapassistEnabled=true` in
  `/etc/xdg/kwinrc`), because only KWin knows quick tiles and can grab the keyboard without a window. Settings >
  Display and appearance > **Multitasking**: Snap windows (KWin's
  `ElectricBorderTiling`) and Show snap suggestions (beta), which is disabled with a line while Snap windows is off.
  Tested with stand-ins for KWin's types (`tools/test_snap_assist.py`); check in a real session, see TESTING.md

### Beta until proven on real hardware
Settings shows a small "Beta" pill next to what is not yet proven on real hardware. The list is data in
`bugos_settings_onderdelen.py` (`BETA_PAGES` for a page title, `BETA_ROWS` for a row or card heading as
`page/anchor`); when the owner confirms a feature works, delete its line there.
- Pages: VPN, Console mode, Captures, Graphics card (FSR 4 / DLSS upgrade, performance tuning), Firewall, App permissions,
  Family, Troubleshoot, Windows apps (Windows in a virtual machine), Headset, Lighting, Battery usage,
  Mobile devices (Phone Link), Nearby sharing, Contrast themes, Controllers (with the controller overlay).
- Rows: Updates > Reset this PC; Sign-in options > Fingerprint; Power > Battery health, Charge limit and Battery usage; Mouse > DPI, Polling rate, Profile, Buttons and DPI stages (gaming
  mouse); Gaming and coding > Turn on with games and the Recent games card (game mode and HDR per game), Performance
  overlay, Let calls through and While you play (game mode 2.0), HDR in games, and the Ready for anti-cheat? card;
  Notifications > the Priority notifications card; Accessibility > Animation effects, Pointer colour, Colour filter, Invert colours,
  Mono audio, Flash the screen for alerts, Live captions, Bounce keys, Mouse keys and On-screen keyboard; Mobile devices > Use as a remote; Display > HDR, SDR content
  brightness, Adaptive sync (VRR), Fix scaling for apps and Windows programs (also High DPI scaling in a Windows program's Advanced options); Console mode > Add my other games
  to Steam; Multitasking > Show snap suggestions (Snap Assist) and Snap layouts.
- Shell (no Settings page or row to carry the pill, so the label lives here): the taskbar's live window previews, the lists in the
  quick menu, and the menus of the desktop, the taskbar and its apps.
- A row on a page that is Beta itself shows no badge of its own while the page title has one; it gets its own once the
  page is proven (Mobile devices > Use as a remote, Console mode > Add my other games to Steam).

A setting the hardware or driver does not support is not shown at all; why goes to the journal once
(`journalctl -t bugos-settings`, "<setting> hidden: <reason>").

## Things to watch out for

- **Nvidia:** we use the "open" Nvidia driver. It works on cards from about 2018 onwards (RTX 20 series and newer, GTX 16 series). For older Nvidia cards we need to sort something out later.
- **Secure Boot key for Nvidia (MOK):** with Secure Boot on, the installer adds Universal Blue's driver key (pinned and checked with sha256 in `iso_live/src/build.sh`). The Store does the same when you move from the normal BugOS (Drivers > Switch, or Add key later): `bugos-nvidia-key`, the same key and check. After the restart a blue "MOK Manager" screen asks for a password, which is always `bugos`. That is on purpose: you type it once, at the computer itself, and only to confirm that key. It does not unlock anything and is not your login password. A random password would be safer in theory, but people can't remember it for one screen. If we ever change this, we generate the password in the installer and show it in the same dialog.
- **Old PCs:** BugOS needs a 64-bit computer with at least 4 GB of memory. Very old PCs (from the Windows XP days) won't work.
- **Windows programs:** not everything works through Wine. Anti-cheat in some online games and heavy programs like Adobe and the newest Office often don't work. That's why BugOS always explains what the alternative is.
  Known (VM test 2026-11-16, Wine 11.21): Notepad++ 8.7 installs and works, but its menu bar shows each menu on its own line. BugOS only sets Wine's colours, not its fonts or sizes, so this looks like a Wine problem; BugOS offers KWrite first anyway. Check again with a newer Wine.
  Narrowed down on 2026-11-23 (containers, Xvfb, Notepad++ 8.9.9.1): a Wine regression, not BugOS. It happens with Fedora 44's Wine 11.21 (staging, wow64), with and without BugOS's colours. It does not happen with Fedora 43's Wine 11.0. Wine's own Notepad is fine. `WINEDEBUG=+menu` shows Wine laying out the menu bar 111 px wide (at 96 DPI; 140 px at 120 DPI) instead of the window width. Nothing helped: resizing, another Windows version (win7/win8.1), hiding Notepad++'s "+ ▼ ✕", or the `DPIUNAWARE` compatibility layer. Parked (2026-11-23): not reported; look again only if other Windows programs show the same thing.
  2026-12-14: a second regression in the development snapshots: MobaXterm 26.7 hangs before its window on Wine 11.22
  (a deadlock in imm32/win32u, see docs/PROGRAMMAS.md). The image now installs the stable Wine 11.0 from Fedora's
  release repo (build.sh); Notepad++'s menu bar was fine on Wine 11.0 (2026-11-23). bugos-exe notices such
  a hang, offers to stop the program or try Proton, and keeps a diagnostic log (`~/.cache/bugos/exe.log`).
  2026-12-15 (review): the hang check only asks when Wine reports the same lock wait twice (65 s apart): one report
  also comes from healthy programs with a slow DLL. A second start of a program that is still stuck asks first, and a
  second program no longer moves the first one's log away. build.sh stops when dnf cannot read the release repo.
- **Phone Link and Nearby sharing run on KDE Connect** (`bugos_phone_link.py`). Its daemon `kdeconnectd` runs only
  while one of the two is on (`bugos-phone-link.service`, condition `~/.config/bugos/phone-link.on`; style.sh routes
  KDE Connect's D-Bus activation through that unit), with `bugos-phone-link-agent` next to it: "File received" with
  Open and Open folder, declining pairing requests the settings do not allow, and the progress and Cancel of transfers
  (it is `org.kde.JobViewServer` in the BugOS session; in the classic Plasma session plasmashell is). One daemon serves
  both: phones are paused (their plugins off, remembered) while Phone Link is off, paired computers only get Share.
  KDE Connect has no "hidden" mode, so Off / My devices only / Everyone nearby is about who may pair, not who can see
  this PC on the network. The firewall rule `bugos-phone-link` (1714-1764 TCP and UDP) goes into the Fedora
  Workstation, home, work and internal zones only while one of them is on, never into public. Restore defaults removes
  it; turning the feature off and on adds it again.
  Not done, on purpose: **Google Quick Share** (Android's "Nearby Share") interop: there is no maintained open
  implementation packaged in Fedora (the open projects are unofficial, follow a private Google protocol and are not in
  Fedora's repos), so BugOS would have to ship and maintain one itself. **Pairing by QR code**: KDE Connect pairs by
  finding the phone on the network and comparing a code on both screens; it has no QR pairing to hand off to, and the
  image has no QR library.
- **Its own system on `kinoite-main`:** BugOS no longer builds on Aurora. Just like Bazzite, it builds on Universal Blue's plain base (Fedora Kinoite with codecs and drivers); the Nvidia version adds Universal Blue's Nvidia driver to it. Because of that, BugOS is also called BugOS on the inside (`ID=bugos`, `ID_LIKE=fedora`) and handles its own updates: `rpm-ostreed-automatic.timer` for the system (staged, active after a restart) and `bugos-update-apps.timer` for the Flatpak apps (daily).

## Glossary

| Word | Means |
|---|---|
| Distro | A "flavor" of Linux. BugOS is a distro. |
| Image | One complete package of the whole system. |
| Container / little box | A closed-off space where a program runs without being able to break the system. |
| Flatpak | The way the Store installs apps. |
| Wine / Proton | The "translator" that makes Windows programs and games work. |
| KDE Plasma | The desktop (the engine) that our BugOS coat sits around. |
| ISO | The file you put on a USB stick to install BugOS. |
