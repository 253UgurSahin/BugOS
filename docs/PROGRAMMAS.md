# Programma's van buiten de Winkel

De Winkel blijft de beste plek voor apps: die krijgen vanzelf updates. Maar mensen downloaden ook programma's van een
website. Dit is wat BugOS dan doet (gebouwd 2026-11-24).

## Linux-programma's van een website

| Bestand | Dubbelklik doet | Programma |
|---|---|---|
| `.AppImage` | Vraagt: **Installeren** (in je startmenu, met eigen naam en pictogram), **Alleen openen**, of **In quarantaine proberen** | `bugos-appimage` |
| `.run` (installatiescript) | Uitleg, en dan openen in een terminal (je ziet wat het doet, kunt antwoorden) | `bugos-appimage` |
| `.rpm`, `.deb` | Eerst de Winkel; anders in een eigen "doosje" (distrobox) | `bugos-package` (was er al) |

- Een geïnstalleerde AppImage staat in `~/.local/share/bugos/appimages/`. Uit je home wordt hij verplaatst, van een
  USB-stick gekopieerd. Een nieuwere versie van hetzelfde programma vervangt de oude.
- Name, icon and window class are read from the AppImage's own squashfs with `unsquashfs` (`squashfs-tools`, in the
  image), without running the file or making it executable. That only happens once you choose **Install** or
  **Just open**. Without `unsquashfs`, the window shows the file name and a generic icon.
- Zonder FUSE 2 (`libfuse.so.2`) start BugOS hem uitgepakt (`APPIMAGE_EXTRACT_AND_RUN=1`). `fuse-libs` zit in het image.
- Weghalen: **Instellingen > Mijn apps** (daar staan ze tussen de andere apps), of `bugos-appimage verwijder <id>`.

## Windows-programma's

- **Dubbelklik** op `.exe`, `.msi`, `.lnk` (snelkoppeling) of `.bat`/`.cmd` (eerst een vraag: een script kan
  bestanden veranderen) opent het met Wine (`bugos-exe`, zoals eerst).
- **Microsoft Office**: `OfficeSetup.exe` en de installatie van 365 worden herkend. Office 365, 2019 en nieuwer
  werken niet goed met Wine (installeren, activeren en inloggen lopen vast). BugOS biedt dan **Microsoft 365 in je
  startmenu** aan: Word, Excel, PowerPoint, Outlook en OneDrive als web-apps, elk in een eigen venster (de echte Office
  in je browser, gratis met een Microsoft-account). Nee kiezen probeert het installatieprogramma toch.
- **Start een programma meteen niet**, dan vraagt BugOS of je onderdelen van Microsoft wilt toevoegen.
- **Installing: one calm window** (2026-12-17). An installer (by its name: setup, install, redist, or a `.msi`) gets
  one BugOS window (`bugos_install_window.py`, run by `bugos-exe` as a coprocess through
  `/usr/libexec/bugos-install-window`) instead of a stack of dialogs and notifications. It asks once: **Install**, or
  **Choose options…** for the installer's own wizard. Then one progress bar with three stages: *Preparing* (the Windows
  folder, a Wine update), *Installing "name"* and *Adding to Start*; it ends with **Open** or **Done**, or one short
  error line (the details go to `exe.log` and the journal, `journalctl -t bugos-exe`). Closing it while it works only
  minimises it.
  - **Unattended** only after you chose Install: the installer type comes from markers in the file
    (`bugos_wine_install.py`): `.msi` gets `msiexec /i /qn /norestart`, Inno Setup `/VERYSILENT /SUPPRESSMSGBOXES
    /NORESTART /SP-`, NSIS `/S`, WiX Burn `/install /quiet /norestart`. InstallShield, Squirrel and unknown types get
    their own window. When the unattended run fails or adds nothing (no new starter, no new 'Programs and Features'
    entry), the installer runs once more with its own window ("The installer needs your input").
  - The Store starts `bugos-exe --install <file>`: you already chose Install there, so it asks nothing more.
  - **Recorded:** what the install added (its 'Programs and Features' keys, its starters and Wine's file associations)
    goes to `~/.local/share/bugos/windows-installs.json`, so an uninstall later removes exactly that.
  - **No Wine left behind:** after the install (also after Cancel or an error), when no Windows program runs and no
    other `bugos-exe` run uses the folder, Wine is stopped (`wineserver -w`, then `-k` after 15 s), so no invisible
    `explorer.exe` window stays on the taskbar.
  - Without a screen (or when the window cannot start) `bugos-exe` keeps its plain dialogs, as before.
- **Uninstalling, like Windows** (2026-12-17): **Uninstall** in Start (right-click a Windows program), in the Store's
  *My apps* and in Settings > Apps all open the same window, `bugos-windows uninstall <key>` (from Start:
  `--starter <file.desktop>`). One question (with "Also remove the Windows folder (C: drive)" when it is the last
  program; a running Wine is asked for that, because its registry files do not have a program that you just installed),
  then the program's own uninstaller **without questions** when its type allows it: `QuietUninstallString`,
  `msiexec /x /qn`, Inno Setup (`_is1`) with `/VERYSILENT`, NSIS with `/S`; otherwise, or when that leaves the program
  in place, its own uninstaller window. Afterwards its starters (start menu and desktop), Wine's file associations
  whose ProgID is gone (`wine-extension-*.desktop`, `x-wine-extension-*.xml`) and the record go, the menus are updated
  and Wine is stopped. A Windows folder that a program still uses stays, and the window says so. Exit code 0 removed,
  1 still there, 2 cancelled. (Until 2026-12 this took the file types of all other programs with it; the next install
  brings those back, once: `restore_file_types` in `bugos_windows.py`.) Tested in `tools/test_wine_install.py` and
  `tools/test_install_window.py`.
- **After an installer** without the install window (no screen): BugOS looks for the starters Wine
  just wrote in the start menu and on the desktop, says the program is installed and asks to open it. Windows programs
  often run side by side, so a run only counts the starters it made itself: not the ones another run already reported,
  and not the ones that another run that is still going more likely made (an installer, or a run that started later).
  Closing a program that was open while you installed something else therefore asks nothing (review 2026-12-15).
- **Welkom** > "Wat ga je doen?" heeft de schakelaar **Ik gebruik Microsoft Office**: dan staat Microsoft 365 meteen in het startmenu.
- **One page** (2026-12): **Settings > Apps and gaming > Windows apps** (Beta) is the one place for Windows apps, on
  every PC (`bugos_settings_wine.py` for the Wine part). `bugos-windows` without arguments opens it; the separate
  *Windows programs* window is gone.
  - **Install a Windows app** (choose an .exe or .msi); the installed programs with **Open** and **Uninstall**;
  - the switch **Microsoft 365 in Start**;
  - under **Advanced**: Microsoft components (Visual C++ 2015-2022, .NET Framework 4.8, .NET Desktop Runtime 8,
    Microsoft fonts, DirectX 9, Visual Basic 6, through `winetricks -q`, which downloads them from Microsoft),
    **Drive C:** and **Reset Windows apps** (an empty Windows folder; the old one is kept).
- **Which Wine** (2026-12-14): the image has the stable Wine of Fedora's release repo (11.0 for Fedora 44, with the
  wine-mono that belongs to it), not the development snapshots from `updates` (`build.sh`). Wine 11.22 deadlocked
  MobaXterm 26.7 before its window appeared (Task Manager showed it, the screen did not): an exiting thread holds the
  loader lock and waits for win32u's lock (imm32, Wine commit 80614331), while the main thread holds that lock and
  waits for the loader lock. Same image and Windows folder with Wine 11.0: MobaXterm opens. `tools/test_image.sh`
  checks the stable version.
- **Dragging files into a Windows program** (2026-12-31): Wine before 12.0 sends dropped files to the program's main
  window instead of the part under the pointer that accepts them, so a file list inside a window gets nothing (seen
  with a test program under Wine 10.0 and 11.0, from BugOS Files; reported for MobaXterm). The build rebuilds only
  Wine's `user32.dll` from the source of the installed Wine with the fix of 12.0 (`build_files/wine-fixes.sh`, the
  `winefix` stage of the `Containerfile`). With Wine 12.0 or later the script skips this fix. `tools/test_image.sh`
  checks that the DLL has it.
- **The BugOS file window in Windows programs** (2027-01, Beta): Wine's own Open, Save and folder windows are replaced
  by the BugOS file chooser, and a folder that a program opens shows in BugOS Files. The same `winefix` stage rebuilds
  `comdlg32.dll` (classic and newer dialogs), `shell32.dll` (the folder tree) and `explorer.exe` with
  `build_files/wine-dialogs`; they start `/usr/libexec/bugos-wine-chooser` (or `bugos-files`) on Linux and wait for it.
  Wine's own window still shows when that does not work, and for programs that put controls of their own into the
  dialog (a dialog template, `IFileDialogCustomize`), which only Wine can draw. `patch.py` changes nothing when one of
  its places is not in a newer Wine; the image check then fails. Existing Windows folders need no reset: Wine loads
  these files from `/usr/lib64`.
- **A program that hangs while starting**: `bugos-exe` runs Wine with only its error messages (`WINEDEBUG=-all,err+all`)
  and watches the first ten minutes for Wine's deadlock message (`loader_section" wait timed out`). One such message is
  no proof: Wine prints it after 5 s of waiting, which a healthy program with a slow DLL (DRM, licence code) also
  causes. Then BugOS only notes "is starting slowly" (for an `.exe` with "BugOS tells you if it gets stuck": only an
  `.exe` gets the stuck question). Wine waits 60 s more and prints it again only when the lock never
  came free: the same thread, the same lock owner, about 65 s later. Then a BugOS window says the program got stuck (it
  runs, but its window never comes) and offers to stop it and try Proton (or only to stop it, without umu-run). No
  keeps waiting; BugOS asks once. Stopping only kills that program's Wine processes in the Windows folder (by its
  Windows path), other Windows programs keep running. Opening a program that is still stuck from before (you chose No)
  asks first whether to stop and restart it, instead of starting a second copy that would wait for the stuck one; No
  then starts nothing. Another run of the same program that BugOS stopped this way ends without a "does not work"
  message (state in `~/.cache/bugos/stuck/`).
- **After a Wine update** BugOS updates the Windows folder itself (`wineboot -u` without a screen, behind a BugOS busy
  window). Wine writes its stamp `.update-timestamp` with a Windows line end (`\r\n`); until 2026-12-14 BugOS did not
  remove the `\r`, so it "updated Windows programs" at every start. Not while another Windows program runs: waiting for
  the update would stop that program after a minute (`wineserver -k`); the update then waits for a later start.
  A program that you open during the update waits for it, as during the first preparation (one lock,
  `exe.prepare.lock`). Both steps stop after 10 minutes when Wine hangs.
- **Diagnostic log**: `~/.cache/bugos/exe.log` has the last runs (the ones before it are in `exe.log.1`): BugOS's steps
  (Windows folder update, colours, start, exit code, a hang and what you chose) and Wine's error messages, at most about
  1 MB of Wine output per run. Every line starts with the number of its run (`[pid]`), because Windows programs often
  run side by side. The log only moves to `exe.log.1` when no other `bugos-exe` run is still going (or past 4 MB), so a
  program that is still starting keeps all its lines in one file. Wine's errors never go to the screen. Send this file
  when a Windows program does not work. A `.msi` also writes its own log, to a file of its run while it installs, kept
  afterwards as `~/.cache/bugos/msi-last.log`; the errors of a failing `.msi` go into `exe.log`.
- Tested in `tools/test_exe.sh` (fake Wine; the hang with a fake that prints Wine's real deadlock message twice, a slow
  but healthy start that prints it once, a second start while stuck, two programs at once for the log, and a program
  that is open while a `.msi` installs).
- `bugos-webapp <https-adres>` opent een web-app in de browser die je in Welkom koos als die een app-venster kan (Edge,
  Chrome, Chromium, Brave), anders een andere geïnstalleerde die het kan, en anders gewoon in de browser.

## Windows apps in a virtual machine (beta)

For Windows programs that do not work with Wine or Proton (Office with activation, Adobe Creative Cloud, Autodesk,
business software that checks the system, tools tied to drivers), BugOS can run a real Windows in a virtual machine
and show its apps as normal windows, the way WinApps and winboat do. **Settings > Apps and gaming > Windows apps**
(`bugos_settings_windows_vm.py`, Beta); the backend is `bugos_windows_vm.py` (no Qt), the command
`/usr/bin/bugos-windows-vm`; diagnostics go to `journalctl -t bugos-windows-vm`.

- **Where it shows:** the *Virtual machine* part of that page only when the processor has hardware virtualization (`/dev/kvm`: AMD-V/SVM or Intel VT-x, on in
  the firmware) and the image has libvirt, virt-install and FreeRDP. Otherwise the page has no virtual machine rows,
  search does not find them, and `journalctl -t bugos-settings` says why
  (`Apps and gaming > Windows apps > Virtual machine hidden: ...`).
- **Your own Windows:** BugOS never downloads or ships Windows. **Set up** asks for a Windows 10 or 11 disc image
  (`.iso`) you own, the Windows account (name and password), memory, processors and disk (defaults: a quarter of the
  RAM, 4 processors, 80 GB that only grows as Windows writes), and an optional
  product key. Windows **Pro** (or Enterprise/Education) is needed: Home has no Remote Desktop host. Without a key the
  answer file uses Microsoft's generic installation key for Pro, which only picks the edition; Windows is not activated
  until you enter your own licence in Windows.
- **Unattended install:** the disc image is copied into libvirt's `default` storage pool (`/var/lib/libvirt/images`,
  `virsh vol-upload`, with a percentage on the page), and a second small disc (`xorriso`) carries `autounattend.xml`:
  disk 0 wiped (EFI, MSR, Windows), the edition, a local administrator account with your name and password, no online
  account screens, the disc's own language (from its label, e.g. `CCCOMA_X64FRE_NL-NL_DV9`; unknown: en-US). At the
  first sign-in it turns on Remote Desktop (the firewall group by its resource name, the same in every language),
  RemoteApp for any program (`fDisabledAllowList`, `fAllowUnlistedRemotePrograms`), time zone redirection, no sleep or
  hibernate, power button = shut down, and then shuts Windows down. That shutdown with Windows on the disk (more than
  8 GB) is how BugOS knows the install is done: the two discs are detached and deleted and the page says Stopped. A VM
  that stopped with almost nothing on its disk, or that has nothing on its disk ten minutes after the start (the disc
  did not boot), ends as **failed** with one line and **Try again**; **Show screen** (virt-viewer, SPICE) shows the
  VM's own screen while it installs. That screen listens on no port (`--graphics spice,listen=none`); virt-viewer
  attaches through libvirt (`--attach`), so no other program on the PC can open it. A VM made by an older BugOS gets
  its screen off the network at its next start (`virsh update-device --config`, on the start's own connection). Windows' UEFI disc waits five seconds for "Press any key to boot from CD": BugOS
  presses Enter through `virsh send-key` for the first 20 seconds, on the connection that started the VM.
- **The VM** (`virt-install --import`): `qemu:///system`, UEFI with Secure Boot (OVMF) and a TPM 2.0 (swtpm), one
  socket with N cores (`host-passthrough`), a SATA disk and discs and an `e1000e` network card (Windows has drivers for
  those on its disc; virtio would need a separate driver disc), libvirt's NAT network `default`. The setup runs as a
  systemd user unit (`bugos-windows-vm-setup`), so it goes on when Settings closes, and ends with one notification.
- **No root at use time:** managing the system libvirt equals root, so
  `/usr/share/polkit-1/rules.d/50-bugos-libvirt.rules` asks an administrator (group `wheel`) in the active local session
  for their password (`org.libvirt.unix.manage`, `auth_admin_keep`); no group change is needed. polkit keeps that per
  process, so every change runs on one virsh connection: the setup asks three times (disks, virt-install, define and
  start), starting, stopping or deleting Windows once. The page, Start and the app windows read the VM's state on
  libvirt's read-only socket, without a password.
  libvirt's daemons start on their sockets (`build.sh`); `tmpfiles.d/bugos-libvirt.conf` makes libvirt's folders under
  `/var` on a PC that got libvirt with an update.
- **Apps as windows:** **Find apps** runs a small PowerShell script in Windows through RemoteApp (from a folder shared
  over RDP) that lists the shortcuts in Windows' Start menu with their icons; you tick which ones go into BugOS's
  Start (Windows' own apps start unticked). **Add app** takes a name and a `C:\...\app.exe` path. Each app gets
  `~/.local/share/applications/bugos-winvm-<slug>.desktop` (`Exec=bugos-windows-vm run <slug>`, its own
  `StartupWMClass`, so the taskbar groups its windows). Starting one starts the VM when it is off (one notification,
  "Starting Windows…") and opens the app with `xfreerdp /app:program:...` (RAIL) as its own window, with the clipboard,
  sound and (switch **Share Home folder**, on by default) your Home folder as `\\tsclient\home`. FreeRDP 3 reads all
  its arguments from stdin (`/args-from:stdin`), so the password is never on a command line. The account is kept in
  `~/.config/bugos/windows-vm/config.json` (mode 0600). The VM's certificate is not checked: it is on libvirt's private
  NAT network on this PC.
- **Windows desktop** opens all of Windows in a window (for Windows Update, settings, installing from inside
  Windows). **Memory** and **Processors** change while Windows is stopped (`virt-xml`); the rows say so while it runs.
  **Stop** asks Windows to shut down; **Force stop** (More) turns it off. **Remove virtual machine** deletes the VM, its
  disk, TPM and firmware variables, and every Start entry. My apps lists the Windows apps too; Remove there only takes
  the app out of Start.
- **From a .exe:** with the VM set up, `bugos-exe` offers it in its one calm window: a program on
  `/usr/share/bugos/needs-windows.txt` (Office, Adobe, Autodesk, SolidWorks, ...) first gets "needs Windows" with
  **Run in Windows** or **Try with Wine**; an install that fails in Wine gets **Run in Windows** in its error line; a
  program that stops at once with Wine gets one question for the VM instead of the components question. Running it
  (`bugos-windows-vm run-file`) shows the same calm window: *Starting Windows*, *"name" in Windows* (its window opens
  as a RemoteApp; the file's folder is shared as `\\tsclient\bugos-file`, so an installer finds the files next to
  it), *Adding to Start* (Find apps, and the new apps that are not Windows' own get a Start entry by themselves), then
  Done with what was added.
- **Limits (honest):** Windows Home cannot be used; one RDP session per user, so a second app reconnects the session
  of the first (Windows shows both); a Microsoft Store (UWP) app has no `.exe` shortcut and is not found by Find apps
  (open it through Windows desktop); GPU acceleration in the VM is the basic display adapter (no 3D for games: use
  Proton for games); USB devices are not passed through yet. Tested with fakes (`tools/test_windows_vm.py`, cases in
  `tools/test_exe.sh`); the hardware checks are in `docs/TESTING.md`.

## Web apps in the Store: Microsoft 365, AI and Google

A web app is only a starter in your start menu: `bugos-webapp` opens the website in its own window, and you sign in
on the website itself. "Install" writes the starter, "Remove" deletes it (your account at the website stays).

- **Microsoft 365** (sidebar): Word, Excel, PowerPoint ... (`bugos_windows.OFFICE`), with "Install all".
- **AI apps**: "AI on the web" (ChatGPT, Copilot, Gemini, Claude ...) above the AI apps from Flathub.
- **Google** (sidebar, right after Microsoft 365, built 2026-12-14): a short line on what it is, then "Google apps on
  the web" as rows with Install, or Remove and Open: Gmail, Google Drive, Docs, Sheets, Slides, Calendar, Meet, Maps,
  Photos, Keep, Translate, YouTube, YouTube Music, and Google Gemini (which stays on the AI page too). Below that
  "Google apps for your computer": every app in `store.json` whose id starts with `com.google.` (Chrome, Android
  Studio, Earth Pro) as normal cards.
- The AI and Google web apps come from `system_files/usr/share/bugos/webapps.json` (`bugos_webapps`): `groep` is the
  page, the optional `ook` lists extra pages (Gemini: `"groep": "ai", "ook": ["google"]`). Addresses are plain https
  paths (`bugos_webapps.ADRES`); each icon is an own BugOS tile from `web_tegel()` in `tools/icons/apps.py` (a colour
  and one or two letters, never the company's logo; regenerate with `python3 tools/icons/make.py --alleen apps`).
- **Store search** finds web apps too ("gmail", "drive", "docs", "youtube"): they show as rows above the cards, with
  the same buttons. The `woorden` of a web app are the search words of its starter in the start menu (`Keywords=`).
- **Real apps first** (2026-12): the Store offers the real Linux app of a service, not its website. A Flathub app
  that is only a website in a wrapper (Portal for Teams, ZapZap for WhatsApp) is there only for a service without a
  Linux app; it has `"web": true` in `store.json`, and its card and page say "Web app (website in its own window)".
  The AI websites stay next to the desktop apps of ChatGPT, Claude and Perplexity (the owner's list of AI services).
  `tools/test_store_catalogus.py` keeps the list of known wrappers and of services with a real app, and fails on a
  web version of a service whose real app is in the Store.
- Tested by `tools/test_store_catalogus.py`.

## De vragen en meldingen: een BugOS-venster

Wat `bugos-exe` en `bugos-package` vragen of melden ("Wil je ... installeren?", "... stopte meteen", "Het installeren is
niet gelukt"), en ook de fouten van de ontwikkelaarsmodus en van een mislukte update, staat in een **BugOS-venster**,
niet meer in kdialog van KDE (gebouwd 2026-11-30).

- Het programma is `/usr/libexec/bugos-vraag` (Python met `-I`, de bouwstenen van `bugos_ui`). De scripts roepen het
  aan via `vraag`, `fout` en `info` in `/usr/share/bugos/lib.sh`.
- De eerste zin wordt de kop, de rest de uitleg. Een vraag heeft **Nee** en een rode **Ja** (Enter = Ja, Escape = Nee);
  een fout of mededeling één rode knop **Sluiten**, een fout ook een rood uitroepteken. Licht en donker, en het past op
  1280 x 800 van 75 tot 150 % (ook met grote letters): een lange naam breekt af, een heel lange tekst schuift.
- Afsluitcodes zoals kdialog: 0 = Ja (of gelezen), 1 = Nee, Escape of het kruisje. 2 = verkeerd gebruikt, 3 = geen
  scherm: dan zet `lib.sh` de tekst in de terminal, en een vraag telt als Nee.
- kdialog staat nog in het image, maar alleen omdat het pakket winetricks hem eist ("kdialog of zenity"). BugOS draait
  winetricks altijd met `-q` (zonder venster), dus kdialog komt nooit in beeld.
- Getest in `tools/test_vraag.py` (en de scripts met een nep-venster in `tools/test_exe.sh` en `tools/test_package.sh`).

## Proton or Wine

Proton is Wine plus DXVK and VKD3D (DirectX on Vulkan), game fixes and Valve's Steam Linux Runtime around it. It is
the better Wine for **games**, and the worse one for **programs and installers**:

- Proton runs each game in its own prefix inside a container: no shared Windows folder, so an installed program, its
  Visual C++ or .NET parts and its settings are not there for the next program, and its start menu shortcuts and file
  associations do not reach the desktop.
- The first Proton start downloads about 1 GB (Proton and the runtime), and every start goes through the container.
- Programs (Notepad++, 7-Zip, MobaXterm, office tools) do not need DXVK; they work as well or better with Wine 11.

So BugOS does not use Proton for everything. Since 2026-12-17 it picks per `.exe` (`bugos_wine_install.py runner`):

- **A game goes to Proton by itself** (umu-run, see below), without a question: an `.exe` that imports Direct3D
  9/10/12, Vulkan, XInput, DirectInput 8 or XAudio2, or sits next to a game engine or store runtime (Unity's
  `UnityPlayer.dll` or `<name>_Data`, Unreal's `Engine/Binaries`, `steam_api`, GOG Galaxy, Epic Online Services,
  `.pak` files). Direct3D 11 and DXGI alone do not count: Electron and Chromium apps draw with them, and an `.exe` next
  to Electron/CEF/Qt files is never a game by its graphics imports alone.
- **If Proton fails** (it cannot be prepared, for example offline the first time, or the game stops within 10
  seconds) BugOS starts it with **Wine** after all, and removes the game folder it just made. The reason is in
  `exe.log` and the journal.
- **Installers and programs stay with Wine**: one shared Windows folder, Start and file associations, no download.
- "Start as game (Proton)" and "Start as program (Wine)" in Files still choose by hand.

## Windows games with Proton (built 2026-12-12)

Wine is fine for programs; games mostly need Proton, the game layer of Steam (Wine plus DXVK/VKD3D for DirectX on
Vulkan, and fixes for thousands of games). Steam, Heroic and Lutris bring Proton themselves. For a loose game `.exe`
(itch.io, a GOG installer, an old game) BugOS uses **umu-launcher** (`umu-run`): Proton outside Steam, inside Valve's
Steam Linux Runtime, the way Steam runs it. Bazzite ships the same launcher.

- **In the image:** `build.sh` installs the official umu-launcher zipapp (version and sha256 pinned) as
  `/usr/bin/umu-run`. It is not in Fedora. `vulkan-tools` (packages.txt) gives `vulkaninfo`.
- **Starting a game:** right-click an `.exe` in Files, "Start as game (Proton)" (`bugos-exe --game`); the same action
  is in `bugos-exe.desktop`. When Wine fails right away on an `.exe` that is no installer, BugOS asks "Is it a game?"
  and offers Proton.
- **First time:** umu-run downloads Proton and the runtime into `~/.local/share/umu` (about 1 GB), behind a BugOS busy
  window. After that it also starts offline. Without internet BugOS says that internet is needed.
- **Own folder per game:** `~/Games/<name>` (a Proton prefix, made with `umu-run createprefix`), so one game cannot
  break another. A general name such as `setup.exe` or `launcher.exe` takes the name of its folder.
- **Remembered:** a game that started is written to `~/.local/share/bugos/games.list` (`path<TAB>game folder`); a
  double-click then starts it with Proton again. An `.exe` inside a game folder (put there by a game's installer)
  goes to Proton by itself. "Start as program (Wine)" (`bugos-exe --wine`) goes back to Wine and forgets the game.
- **Installers:** after a game installer finishes, Files opens its game folder; double-click the game's `.exe` there.
- **No Vulkan on a graphics card** (a VM without 3D, or only software Vulkan): BugOS sets `PROTON_USE_WINED3D=1`, so
  DirectX goes via OpenGL: slower, but the game starts.
- **Not in the image on purpose: `wine-dxvk`.** Its install script picks DXVK or Wine's own DirectX with `vulkaninfo`
  at install time, which for an image means in the build container without a graphics card, and then for every
  computer. On a computer without Vulkan (such as a VM) that would break DirectX 11 programs that work today. Games
  get DXVK through Proton instead.
- Tested in `tools/test_exe.sh` (fake umu-run) and `tools/test_files.py` (the menu); `tools/test_image.sh` checks that
  `umu-run --version` works in the image.

## Android-apps

Zie `docs/STANDALONE.md`, "Android-apps": `.apk` met dubbelklik, F-Droid, elke app een eigen venster.

## Eerlijk over de grenzen

- Not every Windows program works with Wine. Games usually do better with Proton: "Start as game (Proton)", or Steam,
  Heroic and Lutris. Games with kernel anti-cheat (such as Valorant) do not work with Proton either.
- Programma's met anti-cheat, stuurprogramma's (drivers) of diepe Windows-koppelingen werken niet.
- Een AppImage of `.run` van een website krijgt geen updates via BugOS: dat doet het programma zelf (of niet).
- Getest met nagemaakte programma's (`tools/test_programmas.py`, `tools/test_exe.sh`), nog niet op een echte computer.

## Sneltoetsen zoals in Windows

Wie van Windows komt, drukt uit gewoonte dezelfde toetsen. In BugOS opent geen enkele toets nog een KDE-programma: een
toets doet wat hij in Windows doet, of hij doet niets en gaat naar het programma waarin je werkt (gebouwd 2026-11-30).

| Toets | In BugOS | Geregeld door |
|---|---|---|
| Win | Startmenu | bugos-shell (in de klassieke sessie: Plasma) |
| Win+R, Win+S | Startmenu, met de cursor in het zoekveld (in Windows: Uitvoeren en Zoeken) | bugos-panel stap 8 (`startmenu-zoeken`) |
| Win+E | Bestanden | `bugos-files.desktop` |
| Win+I | Instellingen | `bugos-settings.desktop` |
| PrtSc, Win+Shift+S, Win+PrtSc, Shift+PrtSc | Knipprogramma (voor het hele scherm: kies 'Alles'; see 'Snipping Tool' below) | `bugos-knip.desktop` |
| Ctrl+Shift+Esc, Win+Esc | Taakbeheer | `bugos-task-manager.desktop` |
| Win+pijl omhoog | Venster maximaliseren | bugos-panel stap 8 (`maximaliseren`) |
| Win+pijl omlaag | Een gemaximaliseerd of vastgeklikt venster weer gewoon | bugos-panel stap 8 (`terugzetten`) |
| Win+pijl links, Win+pijl rechts | Venster op de linker- of rechterhelft | KWin (standaard) |
| Win+Shift+pijl links of rechts | Venster naar het andere scherm | KWin (standaard) |
| Win+Ctrl+pijl links of rechts | Ander virtueel bureaublad | KWin (standaard) |
| Win+Tab, Win+W | Task view: all open windows side by side, with search | `bugos_overview`; Win+Tab: bugos-panel stap 8 (`wisselaar`, `taakweergave`) |
| Win+D | Bureaublad tonen | KWin (standaard) |
| Win+L | Vergrendelen | KDE (standaard; je ziet het BugOS-vergrendelscherm) |
| Win+plus, Win+min, Win+0 | Vergrootglas | KWin (standaard) |
| Alt+Tab, Alt+F4 | Wisselen tussen vensters, venster sluiten | KWin (standaard) |
| Ctrl+Alt+Del | Afmelden, opnieuw opstarten of uitzetten | KDE (standaard; je ziet het BugOS-uitzetscherm) |
| Win+P | Kiezen hoe je schermen samenwerken | KDE (standaard; nog een venster van KDE) |
| Win+Z | Snap layouts: choose a half, a quarter or the whole screen for the active window | `bugos_snaplayouts` (KWin script) |
| Win+Alt+F | Show or hide the performance overlay in games (BugOS's own; not a Windows key) | `bugos-performance-overlay.desktop` |
| Win+Alt+G | Captures: save what happened (the last 30 seconds, or the length you chose), as in the Xbox Game Bar | `bugos-captures.desktop` |
| Win+Alt+R | Captures: start or stop recording, as in the Xbox Game Bar | `bugos-captures.desktop` |
| Alt+Shift+PrtSc | Turn the last contrast theme on or off, as in Windows 11 (Left Alt+Left Shift+PrtSc; either Alt and Shift work) | `bugos-contrast.desktop` |

Deze toetsen doen niets meer (ze gaan naar het programma waarin je werkt):

| Toets | Deed eerst (KDE) | Weggehaald door |
|---|---|---|
| Ctrl+F1 tot Ctrl+F4 | Wisselen van virtueel bureaublad; daardoor sloot Ctrl+F4 nooit een tabblad | bugos-panel stap 8 (Win+F1 tot F4 blijven) |
| Ctrl+F7, Ctrl+F9, Ctrl+F10 | Het vensteroverzicht van KWin (in LibreOffice is Ctrl+F10 'opmaaktekens') | bugos-panel stap 8 (met de Windows-toets blijven ze) |
| Ctrl+F12 | Bureaublad tonen in de klassieke sessie (in Word: 'Openen') | bugos-panel stap 8 |
| Win+. | Het emojivenster van KDE | style.sh, `kde_sneltoetsen_uit` |
| Alt+Spatie, Alt+F2 | KRunner, de opdrachtbalk van KDE | style.sh, `kde_sneltoetsen_uit` |
| Win+Ctrl+PrtSc | Spectacle: een foto van het venster onder de muis | style.sh, `kde_sneltoetsen_uit` |
| Win+Shift+R, Win+Ctrl+R | Spectacle: het scherm opnemen (een stuk, een venster; Win+Alt+R is now Captures) | style.sh, `kde_sneltoetsen_uit` |
| Tools (de instellingentoets op sommige toetsenborden) | De Systeeminstellingen van KDE | style.sh, `kde_sneltoetsen_uit` |

Hoe het werkt:

- **Bij de bouw** (`build_files/style.sh`, functie `kde_sneltoetsen_uit`). KWin vindt de standaardtoetsen van
  programma's op twee plekken: de bestanden in `/usr/share/kglobalaccel/`, en elke app in `/usr/share/applications/`
  met `X-KDE-Shortcuts` (ook een verborgen app). Spectacle, Dolphin, de KDE-instellingen, het emojivenster, KRunner en
  de Systeemmonitor raken op allebei hun toetsen kwijt, en de eigen sneltoetsbestanden van de laatste drie gaan weg.
  De programma's zelf blijven werken (Spectacle is de stille motor van het Knipprogramma). Konsole (Ctrl+Alt+T), Win+P,
  de schermlezer (Win+Alt+S) en het touchpad blijven.
- **Bij het inloggen** (`bugos-panel standaard`, stap 8; in de BugOS-sessie en in de klassieke). Wat KWin en Plasma zelf
  vastzetten, zet BugOS via kglobalaccel om. Elke regel één keer, en alleen als de toetsen nog precies die van KDE zijn:
  wat je zelf koos, blijft van jou. Wat klaar is, staat in `~/.config/bugos/paneel-sneltoetsen-klaar`. Een regel die nog
  niet kan (kglobalaccel antwoordt niet, de actie bestaat nog niet, of een toets is al van een ander), probeert het de
  volgende keer inloggen opnieuw. kglobalaccel zelf houdt een dubbele toets niet tegen; BugOS vraagt het daarom eerst.
- **Lukt een schermafbeelding niet**, dan vraagt het Knipprogramma of je het nog een keer wilt proberen. Vroeger opende
  dan Spectacle, een venster van KDE.
- Nakijken op je eigen computer: `gdbus call --session --dest org.kde.kglobalaccel --object-path /kglobalaccel --method
  org.kde.KGlobalAccel.shortcutKeys "['kwin','Window Maximize','kwin','Window Maximize']"` geeft de toetsen als
  Qt-codes (Win+pijl omhoog is 285212691, Win+PgUp 285212694).
- Getest: `tools/test_sneltoetsen.py` (de bouwstap op een kopie van het echte bestand van Spectacle, en stap 8 met een
  nagemaakte kglobalaccel), `tools/test_image.sh` (het gebouwde beeld), en in de test-VM met een eigen, virtuele KWin
  (Fedora 44, KWin en Plasma 6.8.3).

Eerlijk over de grenzen:

- Win+pijl omhoog op een venster dat al gemaximaliseerd is, zet het terug: KWin kent alleen 'maximaliseren aan/uit'.
  Win+pijl omlaag minimaliseert een gewoon venster niet (Windows wel); minimaliseren kan met Win+PgDn of de knop.
- Win+R en Win+S openen of sluiten het startmenu, net als de Windows-toets zelf.
- bugos-shell registers Win+X (the menu of the Start button), Win+A (quick menu), Win+N (notifications) and Win+1 to Win+9
  (the apps on the taskbar) itself.
- Win+. (emoji) doet niets tot BugOS er iets eigens voor heeft. Win+PrtSc opent het Knipprogramma (kies 'Alles');
  in Windows maakt hij meteen een foto van het hele scherm.
- Win+P opent nog het schermkeuzevenster van KDE.

## Snipping Tool: circle it on the frozen screen (the Lightshot way)

Print Screen, Win+Shift+S (and `bugos-knip --over N`) take the picture quietly with Spectacle and freeze the screen,
as before. What changed (December 2026) is what happens after you let go of the mouse:

- **The frozen screen stays.** Your part is bright, the rest dimmed, and a small toolbar sits next to it: under it on
  the right, or above, beside, and only for a whole screen inside it (`bugos_knip.toolbar_position`, also on every
  screen of a multi-monitor overlay). The mode bar at the top steps aside meanwhile.
- **Draw right there:** pen (P), highlighter (H), rectangle (R), circle (C) and arrow (A), the editor's four colours,
  undo (Ctrl+Z) and redo (Ctrl+Y). No tool is chosen at first: then dragging inside moves the selection, the eight
  handles resize it and dragging outside chooses a new part. With a tool, dragging inside draws, clipped to the
  selection. Once something is drawn the selection stays put (right-click before that: choose again). Strokes are kept
  in the photo's own pixels, so the result is sharp at 200 %.
- **Finish:** Enter, Ctrl+C, a double-click inside or the red **Copy** put it on the clipboard and in a new file in
  Pictures > Screenshots, and close the frozen screen. No editor opens. **Save as…** (Ctrl+S) asks where (cancel it and
  the frozen screen is back; when saving does not work too, with the reason, and a file you wanted to replace is still
  whole). **Edit** (Ctrl+E) opens the full editor at once, for those who want it. **Esc** stops: nothing saved, nothing
  copied. 'One screen' selects that screen and still lets you draw; 'Everything' finishes at once.
- **Without a mouse:** Tab reaches the mode bar (the main screen gets the keys: it opens last) and Enter presses its
  buttons. After 'One screen' the arrow keys go from screen to screen and Enter takes the bright one; then Tab reaches
  the toolbar there.
- **Then a notification, 'Screenshot'**, with the picture on the card (its `image-path` hint; the shell shows a picture
  file filling the tile), 'Edit' and 'Open folder'. Clicking the card or 'Edit' opens the editor on that file
  (`bugos-knip --bewerk PATH` does the same from the command line). Drawing there saves into that same file and copies
  it again. When that does not work (the disk is full), the picture that was there stays whole and the editor says so;
  closing it, or 'New', then asks first. Started from 'New' in an open editor, the new snip goes into that editor
  instead, as before.
- **The clipboard after the process ended.** On Wayland the clipboard belongs to the program that copied. When it ends, the
  BugOS shell puts the snip back as a PNG (`shell/src/clipboard.cpp`, at most 64 MB), and in the classic desktop Klipper
  does. Klipper only keeps a picture that has the mark `x-kde-force-image-copy` (`copy_picture`), and puts each of those in
  its list; so a stroke in the editor is copied without the mark, and closing the editor adds it.
- **How long the process stays** (`Lifetime`): only the process itself has the snip in every kind (after that a Windows
  program that wants a bitmap gets none from the shell), and a click on the notification only reaches a running process.
  The BugOS shell keeps a card that left the screen in the notification centre, where a click still sends
  `ActionInvoked`, and sends `NotificationClosed` when it leaves the centre; once the sender has stopped, a click does
  nothing (the card just goes). So bugos-knip stays, invisibly, while it owns the clipboard or its card can still be
  clicked (until it is used or closed), at most an hour after its last window closed (an editor opened later from the
  card, or the next snip, starts that hour again); then it closes its own cards (no dead card is left behind) and stops.
  It also stays while a snip is still to come (`snip_in`): 'New' in 3 or 10 seconds hides the editor until then. Without
  a notification service it just copies and saves, silently.
- **One program for all screenshots** (`second_start`). Every other start (the keys, the quick menu, `--over N`,
  `--bewerk PATH`) asks the program that runs. While the screen is frozen, or the photo is being taken, Print Screen
  makes no second one: it only brings the frozen screen back to the front. While 'New' in 10 seconds waits, the photo is
  now, for the editor that waited. A start does it by itself, and is the one that is asked from then on, when the
  program that runs is in another session, has another text size (`one_program`), has a question open that keeps its other
  windows from working, is just ending, or does not answer within two seconds (`bugos_ui.luister` and `al_open`).
- Tested: `tools/test_knip.py` (the toolbar and its place, drawing at 200 %, Esc, Done with a fake notifier, the click,
  `--bewerk`, the lifetime, and with `dbus-daemon` the real D-Bus notifier against a fake service on a private bus) and
  `tools/test_shell.py` (the picture on the card).

## Quarantine: the activity log

When you open an app in quarantine (`bugos-quarantaine`), BugOS keeps a log of everything the app tries and whether
the quarantine let it:

- **Blocked**: writing in the system (`/usr`, `/etc`) and in the app's own folder (both read-only), your own files
  (invisible in quarantine), internet
  when it is off (also DNS), D-Bus (controlling other programs, notifications), your passwords and keys (KWallet,
  keyring, SSH, GnuPG), things of the computer that are not in the box (`/run/media`, ...), and system actions such
  as `mount`.
- **Allowed**: writing in its own quarantine home, starting programs, the screen, sound, internet when it is on, and
  (under the filter "Everything") every file it reads.
- **Failed**: an attempt the quarantine did not stop, but that did not work (a website that did not answer).

How: the app runs under `strace`, started outside the box (strace → bwrap → app), so the app cannot write into or
fake its own log. What bwrap and flatpak do to build the box does not count. The same attempt counts once (x3 when
it tried three times).

- In the window: a live log with counters and a filter (Blocked / Everything but reading / Everything), and
  afterwards **Save log…**. The switch "Log what the app tries" turns it off (some apps run slower under strace).
- In the terminal: the rules first, then afterwards what was blocked; `--alles` shows everything,
  `--zonder-logboek` turns it off.
- In the quarantine folder: `activiteit.log` (the readable log) and `spoor.log` (strace's raw output).

What the box gets of a program that is not part of the system: a single file (an `.exe`, an AppImage, a script in
Downloads) is in `~/Quarantaine` in the box. A program that came with a folder has that folder, read-only: the first
folder below Downloads, `~/Games`, or where BugOS installs apps, else the nearest one with the program's name or the
one its starter works in (`_came_with` in `bugos_quarantaine.py`). Never your home folder itself or a settings folder.
A downloaded AppImage is not executable yet: the box gets a copy that is, which goes away when the app stops.

## Direct apps in the Store (not on Flathub)

Some well-known desktop apps are not on Flathub. The Store shows them as ordinary cards (Install, Open, Update,
Remove, in the download queue) with the line "Downloaded from <vendor> (not from Flathub)". The catalogue entry in
`system_files/usr/share/bugos/store.json` has a `direct` block; the work is done by `bugos-store-direct`
(`system_files/usr/lib/bugos/python/bugos_store_direct.py`, no Qt), which the Store runs like it runs flatpak.

- **Per user, no root.** An app goes to `~/.local/share/bugos/direct/<id>/` (with `state.json`: version, sha256,
  icon) and gets one start menu entry, `~/.local/share/applications/bugos-direct-<id>.desktop`, with Name, Icon,
  Exec, StartupWMClass (when known) and `X-BugOS-Direct=<id>`. Remove deletes exactly those two (an entry without
  our mark is left alone). Installs are atomic: a staging folder, then one rename.
- **Formats.** `jar` (started with `bugos-jar`), `appimage` (also an AppImage inside a .zip, found by its magic
  bytes; started with `bugos-appimage`), `deb` and `rpm` (unpacked in Python: ar + data.tar.{xz,gz,zst}, or the
  cpio payload of an rpm; zstd through `compression.zstd`, `zstandard` or the `zstd` binary). Nothing can land
  outside the app folder, absolute links are re-rooted into it, and nothing is ever setuid: Electron's
  `chrome-sandbox` is not needed, because Chromium first uses its user-namespace sandbox, and Fedora allows
  unprivileged user namespaces. So the app keeps its full sandbox, and we never add `--no-sandbox` (that would
  switch the sandbox off).
- **Icons.** The package's own icon when it has one; otherwise a BugOS letter tile (`bugos-direct-*`,
  `bugos-web-*`), never a company logo drawn by us.
- **Integrity.** HTTPS only (also after redirects). A sha256 from the source is always checked. apt: `InRelease`
  is verified with `gpgv` against the vendor key, only the signed text is read, then `Packages.xz` against
  `InRelease` and the .deb against `Packages`. rpm-md: `repomd.xml.asc` with `gpgv`, then `primary.xml`, then
  the .rpm.
- **Updates.** When the Store opens (and every day through `bugos-update-doosjes.service`, and "Update now") the
  source is resolved again; a different version, sha256 or ETag means "Update". An app that is open is left alone
  (its program reads its files as it goes) and gets the new version the next time it is closed.
- **Fail soft.** When the source cannot be read (gone, changed, not https, no internet) the card says "Download
  page" and the Store opens the maker's page. Nothing is ever installed half or faked.

### Vendor keys

A key is pinned by fingerprint in `store.json` (`resolver.fingerprint`). The key file itself lives in
`/usr/share/bugos/keys/<resolver.key>`:

1. **At build time** `build_files/build.sh` downloads every `key_url` with `bugos_store_direct.fetch_vendor_keys`
   and keeps a key only when its fingerprint matches (computed in Python, and again with `gpg --show-keys`).
2. **On first use**, when the image has no key (no internet while building), the Store downloads `key_url`
   itself, checks the same fingerprint and keeps it in `~/.local/share/bugos/direct/keys/`.

Only the pinned key goes into the keyring given to `gpgv`; any other key in the file is dropped.

| App | Source | Key / fingerprint |
| --- | --- | --- |
| Claude Desktop (`com.anthropic.Claude`) | apt `https://downloads.claude.ai/claude-desktop/apt/stable`, suite `stable`, `main`, package `claude-desktop` | `https://downloads.claude.ai/claude-desktop/key.asc`, `31DD DE24 DDFA B679 F42D 7BD2 BAA9 29FF 1A7E CACE` |
| ChatGPT Desktop (`com.openai.ChatGPT`) | rpm-md `https://persistent.oaistatic.com/codex-app-prod/linux/rpm/x86_64`, package `chatgpt` (the repository OpenAI's own `.rpm` adds) | in the image: `usr/share/bugos/keys/chatgpt.asc` (OpenAI ships it only inside its package), `3BFA 0E4A E8B8 CC16 A2D9 BA68 4A3B 4A56 6C46 60E4` |
| Perplexity (`ai.perplexity.Perplexity`) | apt `https://packages.perplexity.ai/deb`, suite `stable`, `main`, package `perplexity` | `https://packages.perplexity.ai/perplexity.gpg` (binary key), `5CE6 FE16 BD53 3152 E64E FD93 C751 F9CA C952 A583` |
| Technic Launcher (`net.technicpack.Launcher`) | JSON `https://api.technicpack.net/launcher/version/stable4`: the first https address ending in `.jar`, with its build number | none (sha256 when the API gives one) |
| CurseForge (`com.curseforge.CurseForge`) | `https://curseforge.overwolf.com/downloads/curseforge-latest-linux.zip` (a zip or an AppImage) | none |

Claude Desktop is a beta. Chat works with any Claude account; Claude Code and Cowork need a paid plan (Pro, Max,
Team, Enterprise). Cowork does not work yet, because it needs `qemu-system-x86`, `ovmf` and `virtiofsd`, which BugOS
does not have. Anthropic's apt repository publishes `Release` with a detached `Release.gpg` and no `InRelease`; the
resolver reads it the way apt does (InRelease first, then Release + Release.gpg).

### Java: the built-in version and other versions

**Java** (`org.openjdk.Java`) is a `builtin` entry: it shows as built in and cannot be removed; a .jar program
starts with a double-click (`bugos-jar`). The image has one Java, `java-25-openjdk` (`build_files/packages.txt`), in
the read-only `/usr`. Java's page in the Store shows three things:

- **Built in**: the version, for example "Java 25 (OpenJDK 25.0.1)". It is read from the `release` file next to
  the real `bin/java` (no program is started); only when that file is missing, from `java -version`, in the
  background. The answer is remembered per real path. Without the `java` command the page says Java is not there
  and that it comes back with the next BugOS update.
- **Other Java versions**: the LTS versions 8, 11, 17, 21 and 25 (the built-in one shows "Built into BugOS"). Each
  can be installed, updated and removed **per user, without root**: an Eclipse Temurin JRE from the Adoptium API
  (`https://api.adoptium.net/v3/assets/latest/<feature>/hotspot?architecture=x64&image_type=jre&os=linux&vendor=eclipse`,
  `aarch64` on ARM). The answer must give an https link, a sha256, a size and a version of that feature; the
  download must match the sha256 and size. The archive is unpacked strictly (`extract_tar(strict=True)`): an
  absolute name, `..`, a link outside or to an absolute path, or a device refuses the whole download, and nothing
  is ever setuid. It is built in a staging folder and moved in with one rename, to
  `~/.local/share/bugos/java/<feature>/` (that folder is the JAVA_HOME, with `.bugos-java.json`: version, sha256).
  The Store runs `bugos-store-direct java-install <feature>` / `java-remove <feature>` in the same download queue
  as direct apps (progress, Cancel, the Downloads list); `java-check` and `java-list` exist too. "Update" shows when
  Adoptium has a newer build than the installed one (checked when the page opens). Each row shows the path of its
  `bin/java` with **Copy path**, for launchers where you pick a Java path yourself. The page explains that
  Minecraft launchers (Technic, CurseForge, Prism, the official launcher) bring their own Java per modpack.
- **Use for .jar files**: Built in (the default) or one of the installed versions. The choice is the feature number
  in `~/.config/bugos/java`. `bugos-jar` uses `BUGOS_JAVA` when it is set (tests), else that version's `bin/java`,
  else (nothing chosen, or that version removed) the built-in `java`. Removing the chosen version also resets the
  choice.

`BUGOS_ADOPTIUM_API` replaces the API address (the tests use a local server).

Tested without internet by `tools/test_store_direct.py` (a local HTTPS server and a GnuPG key made by the test) and
`tools/test_java_versions.py` (a fake Adoptium API with JRE archives made by the test, bugos-jar, and Java's page).

## Captures: instant replay and screen recording (built 2026-12-16)

Settings > Apps and gaming > **Captures**, like the Xbox Game Bar's Captures, Nvidia Instant Replay and AMD ReLive.

| What | Where |
|---|---|
| Win+Alt+G: save a clip (the last 15 s to 10 min) | `bugos-captures replay` → `org.bugos.Captures.SaveReplay` |
| Win+Alt+R: start or stop a recording | `bugos-captures record` → `ToggleRecording` |
| The settings | `~/.config/bugos/captures.json` (the page writes it; the service reads it on `Reload`) |
| The service | `bugos-captures.service` (user, D-Bus activated, `/usr/libexec/bugos-captures`) |
| The recorder | `gpu-screen-recorder` 5.12.3 (GPL-3.0), built from a pinned tarball in the `captures` stage of the Containerfile |
| Clips | `~/Videos/Captures` (Dutch: `~/Video's/Opnamen`), named `Clip 2026-12-16 21-04-11.mp4` / `Recording ….mp4` |

- **Record what happened** is off by default. On, it keeps the last N seconds in RAM (`-replay-storage ram`) only
  while game mode is on (`~/.config/bugos/spelmodus-aan`), unless you choose **Always**. **Advanced › Store the replay
  in › Disk** keeps it on disk instead; a buffer estimated above a quarter of `MemTotal` (scaled to the largest screen,
  so 10 min at Very high on 5120 x 2160 needs about 8 GB) goes to disk by itself, with a journal line and a line on
  that row. On battery it pauses, which the page says, unless **Record on battery power** is on (that row shows on
  laptops, and on a desktop that runs on its UPS). Before sleep it stops and starts again after: a
  logind delay inhibitor, held only while a recorder runs and let go as soon as it has stopped. A recording you started
  with Win+Alt+R is not cut short for any of this, only by sleep: the replay buffer pauses, or restarts with new
  settings, when the recording has ended. A recorder that crashes or cannot start is tried again after 5 s; after three
  times in a row replay is off until Settings starts it again, with one notification. A minute of recording starts the
  count afresh.
- The shortcuts have one name everywhere (this page, Settings › Keyboard, the `.desktop` actions in KDE's shortcut
  settings): **Save a clip** (Win+Alt+G) and **Start or stop recording** (Win+Alt+R).
- **Capture goes through the screen-cast portal** (`-w portal`, xdg-desktop-portal-kde): the first time, KDE asks
  which screen. The choice is kept (`~/.config/bugos/captures-portal-token`); **Screen › Change…** asks again, and the
  screen you had stays until you choose another one (cancelled, or refused during a recording: nothing changes). No
  `gsr-kms-server` and no file capabilities are installed. The recorder runs in a scope `app-bugos\x2dcaptures-*`,
  so the portal sees the app id `bugos-captures`.
- **"Clip saved"** is a notification with the thumbnail (`ffmpegthumbnailer`), **Open** and **Show in folder**. Its
  category `x-bugos.capture` is on the shell's do-not-disturb allow-list (`MeldingRegels::passesDoNotDisturb`, the same
  list as incoming calls), so it shows in game mode too. The portal's `Inhibit` for the Captures screencast is ignored
  (`MeldingRegels::ignoreInhibit`); otherwise every notification would be silent while replay runs. When the portal
  cannot resolve the app id, the shell asks Captures (`ReplayActive`, `Recording`) at the `Inhibit` and again on each
  `StateChanged` for 10 s, because the portal sends it before the buffer counts as running.
- **Recording** shows a red dot in the tray (StatusNotifierItem, "Recording 0:42"); click it to stop.
- Codec (Advanced): Automatic lets gpu-screen-recorder choose (H.264, or HEVC/AV1 when the screen is larger than
  H.264 allows, like 5120 x 2160); a codec the graphics card cannot encode falls back to Automatic. Without a hardware
  encoder the Background recording section is hidden and a recording falls back to the CPU; with no encoder at all
  only the captures folder stays (the reason goes to the journal, `journalctl -t bugos-settings`).
- Errors are short: "Not supported on this graphics card", "Screen sharing was cancelled", "Not enough free space"
  (under 1 GB), "Couldn't save the clip. The disk is full." `bugos_captures.RecorderOutput` is the one place that turns
  the recorder's lines into these; a recording counts as running once the recorder says so, and stops at the first write
  that fails for lack of space. Details go to the journal (`journalctl --user -t bugos-captures`).
- An mp4 only plays with the index that is written at the end, so a recording never runs into a full disk: under the
  same 1 GB (`MIN_FREE_BYTES`) it ends and is saved ("Recording saved", "Stopped because the disk is almost full."). A
  clip is only begun when it fits. When the recorder still could not finish a file, or died in the middle of one, that
  file goes to the trash if it has no index at all (`never_plays`); with any doubt it stays.
- Tested: `tools/test_captures.py` (arguments, settings, names, `--info` parsing, the service on a private bus with a
  fake recorder and a fake notification server, the save hook, the Settings page), `shell/test/meldingen_test.cpp`
  (the allow-list and the Inhibit filter), `tools/test_sneltoetsen.py` (Win+Alt+G and Win+Alt+R).

Honest limits:

- Neither the portal nor gpu-screen-recorder says which screen was picked, so the Screen row shows only **Change…**
  (and only with two or more screens), not the monitor's name.
- A screen share by another app that starts while replay runs, and whose app id the portal cannot resolve, does not
  silence notifications (the shell asks Captures and lifts it).
- Not yet checked on real hardware: the portal app id from the scope, the tray icon, and kglobalaccel picking up the
  shortcuts from the `[Desktop Action]` groups.
