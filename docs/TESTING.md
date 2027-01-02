# 🧪 Trying BugOS

## Step 1: Turn on the bakery (once)

1. On GitHub, go to this repo, then **Actions**. Turn on the workflows if GitHub asks you to.
2. GitHub builds BugOS once a week (Monday night), and whenever you start **Actions > BugOS bouwen > Run workflow** yourself. You see a green check mark ✅ when it worked.
3. Go to your GitHub profile, then **Packages**, then `bugos`, then **Package settings**. Set the visibility to **Public**. Do the same for `bugos-nvidia`. This is needed, otherwise computers can't fetch the updates.

## Step 2: Make a USB stick (ISO)

1. Go to **Actions**, then **BugOS ISO maken**, then **Run workflow**.
2. Choose `bugos` (normal PC) or `bugos-nvidia` (PC with an Nvidia card).
3. Leave "tag" on `latest` and "soort" on `live` (the "try it first" stick).
4. Turn on "publiceren" if the ISO should become a real download (a GitHub Release). Leave it off if you only want to test. (Only the live stick is published; the classic stick is always a 7-day test download.)
5. After about 30 to 60 minutes the ISO is at the bottom of the page (**Artifacts**), or under **Releases** if you published it.
6. Put it on a USB stick with **BugOS Switch** (Windows), [Fedora Media Writer](https://fedoraproject.org/workstation/download) or [balenaEtcher](https://etcher.balena.io/).

This is what the "try it first" stick looks like when it starts:

<img src="../website/assets/live.webp" width="640" alt="Welcome to BugOS: choose Try first or Install BugOS">

The stick and the installer start in English. In the installer you pick your own language, keyboard and time zone.

## Step 3: Try it in a virtual PC (the safest way)

A virtual PC is a "computer inside your computer". Your real computer stays exactly the way it is.

- **Windows:** use [VirtualBox](https://www.virtualbox.org/). Make a new machine, choose the ISO, give it 4 GB of memory and a 40 GB disk, and turn on EFI.
- **Linux:** use GNOME Boxes or virt-manager, or `tools/vm-qemu.sh` (see below).

## Step 4: Test the updater (before you publish)

**Actions > BugOS update test > Run workflow** installs an older BugOS (`from_tag`, for example `2026.12.09`) in a
virtual PC on GitHub, set up exactly like the USB installer leaves it. Then it checks, with restarts in between:

1. the first start switches to signed updates by itself (`bugos-ondertekend`) and gets the newest version;
2. after a restart the newest version runs, signed; the update check finds nothing new;
3. "Go back to the previous version" works, and BugOS does not undo it on its own;
4. the update check then offers the new version, and "Update now" brings it back;
5. after every restart the desktop of the account that was there comes back, with its files and its theme, and nothing
   crashed in the new version.

To try a trial build before it goes to everyone, start from the version that is out now (`from_tag`, for example
`2026.12.21`) and fill in the tag of the trial build as `to_tag`: the name of its branch.

It takes about half an hour. A green check mark means an installed PC really updates itself. The logs and pictures of the
screen are under **Artifacts**.

## Building and testing on your own computer (without GitHub)

`tools/iso-local.sh` builds BugOS and the USB stick locally. It does what `build.yml` and `iso.yml` do, but faster:
a full build (system + ISO) takes about 20 minutes, the system alone about 10.

**On Linux** (with podman, as root):

```bash
sudo tools/iso-local.sh . uit                          # system + ISO in ./uit
sudo ALLEEN_BEELD=1 tools/iso-local.sh . uit           # only the system (for a VM that already runs BugOS)
```

**On Windows** (Docker Desktop): first export the repo with Linux line endings, then build in a podman container:

```bash
git -c core.autocrlf=false archive HEAD | tar -x -C /c/bouw/repo
docker run --rm --privileged -v bugos-podman:/var/lib/containers \
    -v C:/bouw/repo:/repo:ro -v C:/bouw/uit:/uit quay.io/podman/stable bash /repo/tools/iso-local.sh /repo /uit
```

The script uses the kernel's own overlay (not fuse-overlayfs, which was slow and left half-written files) in its
own storage folder, and stops if that is not available. `ISO_ZSTD=19` packs the stick as small as GitHub does
(much slower); the default 3 is fine for testing.

### The fast round: update a test VM instead of reinstalling

A BugOS installed from a local ISO gets its updates from GitHub (`ghcr.io/253ugursahin/bugos:latest`), like the real ISO. The steps below point a test VM at your own registry instead.

Installing from the ISO takes 40-60 minutes. For every next round of fixes, let the test VM fetch the new system
itself, the way a real BugOS update works:

1. Once, on your computer: a small registry. `docker run -d --restart unless-stopped -p 5000:5000 --name bugos-registry registry:2`
2. Once, in the VM: trust it. Put this in `/etc/containers/registries.conf.d/50-bugos-lokaal.conf`:
   ```
   [[registry]]
   location = "10.0.2.2:5000"
   insecure = true
   ```
   (`10.0.2.2` is your computer, seen from a VirtualBox or QEMU VM with NAT networking.)
3. Each round: build only the system and put it in the registry
   (`ALLEEN_BEELD=1 REGISTRY=host.docker.internal:5000` on Windows, `REGISTRY=localhost:5000` on Linux), then in the VM:
   `sudo bootc switch --transport registry 10.0.2.2:5000/bugos:lokaal` and restart. After the first switch,
   `sudo bootc upgrade` is enough.

### QEMU on Linux

`tools/vm-qemu.sh` runs BugOS in QEMU with KVM: fast, with a virtio graphics card (`GL=1` for 3D) and UEFI.

```bash
tools/vm-qemu.sh nieuw uit/BugOS-main-lokaal-*.iso    # install
tools/vm-qemu.sh start                                 # after installing
tools/vm-qemu.sh foto scherm.png                       # screenshot
tools/vm-qemu.sh bewaar schoon / terug schoon          # snapshots (VM off)
```

## Already on Fedora Atomic or another Universal Blue image? Then you can do it without a USB stick

Type this in the terminal:

```bash
sudo bootc switch ghcr.io/253ugursahin/bugos:latest
```

Then restart the computer. Want to go back? Use Settings > Updates and info, or hold Shift (or press Esc) while the computer starts and pick the previous version in the start-up menu.

## What should you test?

- [ ] Does BugOS Welcome appear after you sign in for the first time?
- [ ] Does choosing light/dark work?
- [ ] Is the taskbar at the bottom, with the ladybug as the start button?
- [ ] Connect to Wi-Fi and Bluetooth
- [ ] Double-click an `.exe` (for example Notepad++)
- [ ] Double-click `MobaXterm_Personal_26.7.exe` (the portable one): its window opens; double-click it again while it
      runs: no "BugOS is updating Windows programs" window. If something goes wrong, send `~/.cache/bugos/exe.log`
      (and `exe.log.1`)
- [ ] **Drag into a Windows program**: in MobaXterm, connect to a server and drag a file from Files onto the file
      list on the left: it is uploaded to the folder that is shown there
- [ ] **BugOS file window in Windows programs**: in MobaXterm, download a file from a server and upload one: the
      BugOS file window opens (not Wine's grey one) and the file arrives where you chose. "Open folder" on the download
      opens BugOS Files. In Notepad++: Open, Save as (an existing name asks Replace) and Settings that ask for a folder
- [ ] Search for "Game mode" in the start menu and turn it on and off again
- [ ] **"Keep this display?" with a second monitor** (Settings > Display):
  - [ ] Choose another resolution for that monitor and pull its cable while the question is open. Wait until the question
        is gone and plug the monitor in again, also into another port: within a few seconds it has its old resolution
  - [ ] Choose another resolution and hold the power button while the question is open: after signing in the old
        resolution is back. `journalctl -t bugos-display` says "going back: … as before" both times
  - [ ] "Only 2" and "Duplicate" with the question open and the cable out: with the cable in again both screens
        are on as before
- [ ] **Gaming, on real hardware** (none of this has run on a real PC yet; see `docs/GAME_MODE.md`):
  - [ ] Settings > Display on an HDR screen: turn **HDR** on, do nothing: after 15 s "Keep this display?" turns it off
        again. Turn it on again and press Keep: it stays on, and **SDR content brightness** appears and changes the
        brightness of ordinary windows. Turn it on once more and hold the power button while the question is open: after
        signing in HDR is off (`journalctl -t bugos-display`: "going back: DP-1 as before")
  - [ ] HDR on and kept: `kscreen-doctor -j` shows both `"hdr": true` and `"wcg": true` for the screen (BugOS switches
        them together, as KDE does), the HDR switch in Settings still reads on after reopening the page, and an HDR
        video or game looks bright and saturated, not washed out. `journalctl -t bugos-display` has an `applied` line
        with what KWin reported; a `does not report it` or `refused` line says why it did not stick
  - [ ] Settings > Display: set **Adaptive sync** to Automatic, then Always: `kscreen-doctor -o` shows the same VRR
        policy each time
  - [ ] Welcome, while **offline**: turn on "I'm going to play games": the text under it says Steam comes once you are
        online (before you press Next). Press Let's go, connect to Wi-Fi, sign out and in again: the Store opens on
        **Downloads** and installs Steam; afterwards Steam starts silently in the tray and a notification says so
  - [ ] The same over a **phone hotspot** (metered): nothing downloads until you are on Wi-Fi or a cable
  - [ ] Game mode on: `systemctl --user list-timers` no longer shows the BugOS update and backup timers,
        `cat ~/.config/bugos/game-mode-paused` lists what waits, Night Light stays off (Settings > Display) and the
        screen does not blank. `systemctl list-units 'rpm-ostreed-automatic*'` shows an automatic update waiting
        ("activating") instead of running
  - [ ] The same while a cloud backup runs (`systemctl --user start --no-block bugos-cloud-backup.service`, with a few
        large new files): the upload stops at once, and Settings > Apps and gaming > Gaming lists Cloud backup under
        "While you play" as waiting now
  - [ ] Game mode off: the timers are back (`systemctl --user list-timers`), Night Light comes back, the update runs, and
        the backup starts again and finishes
  - [ ] Game mode on, then sign out and in again: game mode still shows on, and `systemctl --user status
        bugos-game-mode-helper` is active again (Night Light still off)
  - [ ] File indexing: suspend it yourself (`balooctl6 suspend`), turn game mode on and off: `balooctl6 status` still
        says suspended
  - [ ] During game mode (Do not disturb on), get a call (for example a Telegram or WhatsApp-web call, or
        `notify-send --category=call.incoming Call Test`): it shows; a normal chat message stays quiet
  - [ ] Settings > Gaming and coding > **Ready for anti-cheat?** on the owner's PC (5900X, RX 9070 XT): Secure Boot,
        TPM 2.0, IOMMU, kernel, lockdown and drivers all say OK. If not, follow the advice on the row and check again
  - [ ] A computer with an Nvidia card and BugOS for Nvidia, installed with Secure Boot off: **Ready for anti-cheat?** has
        **Add key** on Secure Boot and Only signed drivers. Add key, password, Restart now, the steps on the blue screen:
        the row then says to turn on Secure Boot. Do that in the BIOS/UEFI: the Nvidia driver still works
        (`nvidia-smi`), and both rows say OK
  - [ ] With Steam installed: **Steam Big Picture** is in the start menu (also when the start menu had been opened
        before Steam was installed) and opens Steam in Big Picture
  - [ ] Settings > Gaming and coding > **Gamescope for Steam**: Install, as a family member who is not an
        administrator: BugOS asks for an administrator's password, and after it the row disappears. Paste the launch
        options into a game in Steam: it starts in gamescope at the screen's size
  - [ ] Settings > Gaming and coding > HDR in games > **Restart Steam**: in Task Manager, Steam shows as its own app,
        not under Settings; closing Settings leaves Steam running
  - [ ] **Game mode with games (beta)**, the owner's PC (Steam from the Store, Hearts of Iron IV with Proton):
        `systemctl --user status bugos-game-watch` is active. Game mode off; start the game from Steam: within a few
        seconds game mode turns on (the "Game mode is on" display message), quit the game: about 10 seconds later it
        turns off. `journalctl --user -u bugos-game-watch` has "game started: Hearts of Iron IV (steam:394360 ...)",
        "game mode turned on", "game ended" and "game mode turned off". Note how many seconds the start took
  - [ ] The game is in Settings > Gaming and coding > **Recent games** with its Steam name. Options > Game mode
        **Off**: start the game, game mode stays off. **Always on** with **Turn on with games** off: it turns on.
        Back to Automatic
  - [ ] Turn game mode on yourself, start and quit the game: game mode stays on. Start the game (game mode goes on),
        turn game mode off in the quick menu: it stays off until you quit; the next start turns it on again
  - [ ] Two Steam games or a game and its launcher (Paradox Launcher, then HOI4): game mode stays on from the
        launcher into the game and goes off once, after the last one
  - [ ] **HDR per game**, 5120x2160 OLED with HDR **off** in Display: Recent games > Hearts of Iron IV > Options > HDR
        **On**. Start the game: the screen switches to HDR before the game's window shows (Settings > Display > HDR is
        on while it runs, `journalctl -t bugos-display` has an `applied` line), the game looks right at 125 %.
        Quit: HDR is off again. Note whether the switch came too late for the game (it then starts in SDR)
  - [ ] HDR on in Display, a game set to HDR **Off**: off while it runs, on again afterwards. Turn HDR back on by hand
        while the game runs: after quitting it stays on (your change wins)
  - [ ] Display > HDR says "Changes while a game with its own HDR setting runs (Recent games)" and HDR in games says
        "Off for games set to HDR Off in Recent games"; with HDR in games off and a game on HDR On, Recent games says
        Windows games only use HDR with HDR in games on. Each link opens the other setting
  - [ ] A screen without HDR (a second SDR monitor only): Recent games has no HDR choice, and `journalctl -t
        bugos-settings` says "Gaming > Recent games > HDR hidden"
  - [ ] Console mode (Steam full screen) with a game: game mode follows the game there too; HDR is left to gamescope
        (the journal says "not a desktop session with KWin")
- [ ] **Priority notifications (beta)**, Settings > Notifications: Incoming calls and Reminders on, Apps lists the
      chosen apps. Do not disturb on, game mode off: a Discord call (Discord from the Store, a friend rings you in a DM
      while Discord is in the background) shows its notification; a Discord chat message stays quiet. Incoming calls
      off: the call waits too. With game mode on and **Let calls through** off, the Discord call stays quiet even with
      Incoming calls on (the Calls row says game mode decides); with Let calls through on it rings over a fullscreen
      game. Add an app under Apps (for example Telegram): its messages show during Do not disturb; Remove: they wait
      again. `notify-send --category=alarm.ringing Reminder Test` shows during Do not disturb while Reminders is on.
      If Discord's call does not show: `dbus-monitor "interface='org.freedesktop.Notifications'"` while it rings, and
      note its app name, desktop-entry hint, title and body
- [ ] Run `bugos-updates status` in the terminal
- [ ] A laptop that slept all night (lid closed, on Wi-Fi): open it. A minute later `journalctl -b -u
      NetworkManager-dispatcher | grep "internet is back"` names both updates, `systemctl status rpm-ostreed-automatic`
      shows that it ran, and Settings > Updates > Update details says "Last checked for updates: today".
      `systemctl --user status bugos-update-doosjes flatpak-user-update` (apps that are installed only for you) shows that
      both ran too, a few seconds after Wi-Fi was back
- [ ] Open **Settings** and search for "wifi"
- [ ] Open **Troubleshoot** (Start menu, Win+X, or Settings > Updates and system > Troubleshoot) and mute the sound:
      the headline says "1 problem found" and the row says "Sound · Muted" with an **Unmute** button. Unmute: after a
      moment it checks again and says "No problems found" (automated: `QT_QPA_PLATFORM=offscreen python3 tools/test_help.py`)
  - [ ] Plug a monitor or TV with speakers into HDMI/DisplayPort and switch its sound profile off (pavucontrol >
        Configuration > Off) while no other output is chosen: Troubleshoot says "Sound output · HDMI audio is off"
        with **Use HDMI audio**, which brings the sound back on the screen
  - [ ] Pause a printer with a job in its queue for more than 10 minutes: "Printer · Print queue is stuck" with
        **Clear print queue**; `lpstat -o` is empty afterwards
  - [ ] Bluetooth headphones in headset mode (call quality) with no call running: "Bluetooth audio · Headset mode (low
        quality)" with **Switch to high quality**
  - [ ] A slow start (over 60 s of kernel, initrd and userspace in `systemd-analyze time`): "Startup · Slow startup"
        with **Startup apps**. When `systemd-analyze blame` shows NetworkManager-wait-online over 15 s and there is no
        network mount, **Don't wait for the network** asks for an administrator's password and then
        `systemctl is-enabled NetworkManager-wait-online.service` says disabled
  - [ ] `journalctl -t bugos-troubleshoot` has the details (slowest startup units, crashes, sound cards); the page
        shows only the state and the action
  - [ ] **Save report…**: the dialog says "Includes system logs and hardware details. No personal files.", Details
        lists the files. Save to Documents: the toast says "Report saved" with **Show in folder**. Open the
        `bugos-report-YYYYMMDD-HHMM.tar.zst` (`tar --zstd -tf`): exactly those files in one folder, no user name,
        home path, computer name, MAC or IP address, e-mail address or Wi-Fi name in any of them. As a family member
        who is not an administrator, "Include system logs" asks for an administrator's password.
        (`bugos-help --report` does the same from a terminal; automated: `python3 tools/test_report.py`.)
        For experts who need everything (also personal data, for a Fedora bug report): `sudo sos report`
- [ ] Settings > Apps > My apps > **…** > **Advanced options** (automated: `python3 tools/test_app_options.py`):
  - [ ] **Terminate** on a running app (VLC): it closes at once ("VLC was terminated.")
  - [ ] **Repair**: the Store opens on Downloads with "Repairing…", then "Repaired"; the app keeps its settings
  - [ ] **Reset** asks "This deletes VLC's settings and data on this account."; afterwards the app starts like the
        first time and `~/.var/app/org.videolan.VLC` is in the trash (restore it from Files to undo)
  - [ ] A Windows program has only Terminate (it closes every Windows program: they share one Wine folder)
  - [ ] An app that crashed twice today: Troubleshoot > Apps says "<App> keeps crashing" with **Repair**, which opens
        that app's Advanced options; **Repair all apps** runs `flatpak repair` (asks for an administrator's password)
- [ ] Open **Backup** and make a backup to a USB stick
- [ ] Try **BugOS Switch** on a Windows PC (steps 1 and 2 are safe, they change nothing on your PC)
- [ ] BugOS Switch step 2: add another folder (for example on D:), then remove it again with '(remove)'; the size at the top changes with it
- [ ] On a PC with OneDrive: BugOS Switch asks about files that are only in OneDrive; choose No, and in BugOS the summary names them
- [ ] In BugOS, **Bring everything from your old PC**: transfer, then **Undo everything**. Files from the old PC are in the trash, a file you changed in between stays, settings, Wi-Fi and printers are back to how they were
- [ ] Open the **BugOS Store** and install something
- [ ] Store → **Google** (right after Microsoft 365): Install **Gmail**: it is in the start menu (search "mail" there) with its own rose "Gm" tile, **Open** opens Gmail in its own window, **Remove** takes it out again. Google Gemini is on both the Google and the AI apps page; Chrome and Earth Pro are cards below the web apps. Search "youtube" in the Store: YouTube and YouTube Music as rows above the cards (automated: `QT_QPA_PLATFORM=offscreen python3 tools/test_store_catalogus.py`)
- [ ] Store **install queue**: click Install on three apps quickly, one after another. The first says "Installing… 45%", the others "Queued"; the sidebar shows "Installing 3 apps". `ps aux | grep "flatpak install"` never shows two at once, and the apps arrive in the order you clicked
- [ ] Store queue: click the sidebar button: the **Downloads** list shows the running app with a progress bar, the queued ones in order, and finished ones below. Cancel a queued app: it says "Cancelled" and is never installed
- [ ] Store queue: cancel an app **while it installs** (Cancel on its page or the cross on its card): the install stops within a few seconds, the app is not in the start menu and not in `flatpak list --app`, the next app in the queue starts. `flatpak repair --system --dry-run` reports nothing broken
- [ ] Store queue: pull the network cable while the queue runs: the running app says "Failed" with "Try again", the next ones still try (and fail the same way); plug the cable back in, click "Try again": it installs
- [ ] Store queue: Remove an app while another installs: the remove waits ("Queued") and runs afterwards
- [ ] **BugSSH** (Beta), comes with BugOS (the build needs the secret `BUGSSH_TOKEN`): it is in Start and opens in its own window with its own icon on the taskbar. On a Dutch system the whole window is Dutch. Connect to an SSH server, open a file from the list next to the terminal, restart the PC: the saved session is still there
- [ ] Store → **Java**: the page shows the built-in version ("Java 25 (OpenJDK 25.0.x)", the same as `java -version`). Install **Java 17** under "Other Java versions": the button says "Installing… n%", Cancel works, and afterwards the row shows `~/.local/share/bugos/java/17/bin/java`; **Copy path** and paste it in a terminal with ` -version`: Temurin 17. Choose "Java 17" under "Use for .jar files" and double-click a .jar that prints its Java version (or check `~/.cache/bugos/jar.log`); then Remove Java 17: the choice goes back to "Built in" and the .jar starts with the built-in Java again
- [ ] Store queue: close the Store while two apps are queued: it stays open on the Downloads list with "One moment…", finishes both, then closes by itself. Do the same with the cable pulled: it stays open with the failure
- [ ] After installing BugOS (with internet): the Store works within a few minutes (Flathub is set up), and nothing else is installed by itself. A photo opens in BugOS Photos, a .txt in the BugOS Text editor and a PDF in the BugOS PDF reader (double-click in Files). The calculator key opens the BugOS Calculator. In the PDF reader: drag over text and Ctrl+C, click a link, Ctrl+F, Ctrl+P to a real printer, a PDF with a password. Firefox has the normal window title bar (no buttons in the tab bar)
- [ ] On the normal stick **without internet**: "Install BugOS" is off and the stick says to connect first; "Choose Wi-Fi" helps; after connecting the button turns on
- [ ] Install BugOS, then pull the cable / turn Wi-Fi off before the first start, sign in (it must not wait), then connect: within about 5 minutes the apps arrive (`systemctl status bugos-first-boot`)
- [ ] A BugOS from before Firefox and Steam were Flatpaks, after the update and signing in: Firefox has your bookmarks and history, Steam still knows you and your games
- [ ] Store → **My apps**: every app has **Remove** (also Firefox and Steam). Remove Firefox, restart twice: it does not come back by itself. Install it again from the Store: it is back
- [ ] Settings → Apps and gaming → **My apps**: the same list, each with **Remove**; removing asks first and then the app is gone from the list
- [ ] The ladybug on the taskbar is the **BugOS start menu**: search for "wifi" and open the page; the Windows key opens the menu
- [ ] **Start finds your files** (Beta): type a part of the name of something in Downloads: it is under "Files and folders" within a second. Type "zip": your newest archives are on top, Enter opens the first. Right-click one: "Show in folder" opens Files with it chosen, "Pin to Start" makes a tile. A name with one typing mistake is found too
- [ ] **Files, Downloads**: the newest download is on top; click **Archives**: only archives are left, a second click or Esc shows everything again. Sort by name, go to another folder and back: still by name
- [ ] **Right-click an app in the start menu** (a pinned tile, a line in "All apps", a search result): a menu for that app, not the Start button's list. Firefox: "Open", "New window", "New private window" (opens a private window), "Pin to Start"/"Unpin from Start" (the tile appears or disappears at once, the menu stays open), "Pin to taskbar"/"Unpin from taskbar" (the icon appears or disappears on the taskbar at once), "Uninstall" (opens the Store on Firefox; nothing is removed until you confirm there). A BugOS app (Files) has no "Uninstall". The right-click never starts the app; a click next to the menu only closes it; the menu never sticks out of the start menu. Keyboard: Menu key or Shift+F10 on a highlighted app opens it, arrows and Enter choose, Esc closes. Right-click the Start button itself: still Task Manager, Settings, Files, Terminal, Troubleshoot
- [ ] **Start, Recently used below Pinned** (new desktop, fresh user): open Start: below Pinned and Recommended "Recently used" says "Apps you open will appear here."; "All apps ›" still opens All apps. Open an app from Start, one from a pinned taskbar button and one from Files or a terminal (its window opens): all three are on top in Recently used, newest first, each once, at most 15, never a Settings page or a dialog. With 15 apps the page scrolls and still opens at the top (Pinned in view). Switching to another virtual desktop with apps open there does not move them up. Settings → Privacy → "Remember the files you opened" off (Start closed, then open it): the list is already empty and stays empty until it is on again; "Clear the list of recent files" empties it too
- [ ] **Start, Recently used stays and sees every app** (the owner's PC): start Chrome and Steam without Start (Chrome from its pinned taskbar button or a link in Files, Steam from a desktop shortcut or a terminal with `flatpak run com.valvesoftware.Steam`): open Start right after, both are on top of Recently used. Sign out and in, then restart: the list is still there, in the same order (`~/.config/bugos/start-recent-apps`). Apps that start by themselves at sign-in (Steam's autostart) do not jump to the top just from signing in. `journalctl --user -b | grep bugos-shell` shows no "no systemd user manager" line
- [ ] **Start, All apps below Pinned** (new desktop, Settings → Display and appearance → Start menu → All apps; also on a big screen and in light, dark and true black): open Start: Pinned, Recommended, then "All apps" A to Z under letter headers in the same page; the wheel and touchpad scroll smoothly, the page always opens at the top. "All apps ›" scrolls to the list. Keyboard only: Down from the search field to the first tile, arrows over the tiles and into the list, Up back, Enter opens, typing searches, Esc closes. Right-click an app in All apps: Pin to Start, Pin to taskbar, Uninstall (Store) work as on a tile. Settings → Appearance → **Taskbar and Start**: Grid (tiles, no letters), Recently used (the default), Nothing (only Pinned): each change shows the next time Start opens, without signing out; at 150 % text the rows and tiles grow and nothing overlaps
- [ ] **Copy, close the app, paste**: copy text in the Text editor, an emoji (Win+.), a result in the Calculator, a photo in Photos and a file in Files (also Ctrl+X). Close the app each time, then Ctrl+V in another one: it is there. Copy a password in KeePassXC or Bitwarden: after the time you set there it is gone from the clipboard, and it does not come back when you close that app
- [ ] The **quick menu** (two sliders, next to the system tray): turn Wi-Fi off and on; the little arrow next to Wi-Fi opens Settings
- [ ] **Quick menu, sound output** (speakers plus the OLED over HDMI/DisplayPort, then a Bluetooth or USB headset): the "›" next to the volume slider opens Sound output; each output has the right icon and the screen shows by its own name; the current one is marked. Play music in Firefox, move it to another output in Settings → Sound, then pick an output in the quick menu: the music follows. "More volume settings" opens Settings → Sound. With only one output there is no "›"
- [ ] **Quick menu, edit mode**: the pencil shows an unpin badge on every button, "+ Add" and "Done"; a click on a button does not switch it. Unpin Mute, add Power mode and Keep awake, drag Power mode to the front (and move one with Ctrl+arrows), Done. Close and open the menu, sign out and in: the same buttons in the same order
- [ ] **Quick menu, added buttons** (each opens its Settings page on right-click): Airplane mode turns Wi-Fi and Bluetooth off and on; Mute mic mutes the microphone (Settings → Sound agrees); Power mode switches Power saver / Balanced / Performance (`tuned-adm active` follows); Keep awake keeps the screen on past the screen-off time, also with the menu closed; Snip starts a screenshot after a second; Hotspot (with internet over a cable) shows the network name, "Show password" shows the password, and a phone can connect and use the internet; with internet over the only Wi-Fi adapter it says to connect a cable instead of dropping the Wi-Fi; Airplane mode with Bluetooth off before: Bluetooth stays off afterwards; Project switches PC screen only / Duplicate / Extend / Second screen only with two screens; Accessibility switches the magnifier and large text; VPN connects a saved VPN or WireGuard connection. A button the PC cannot do (Energy saver on a desktop, Keyboard layout with one layout) is not offered in "+ Add"
- [ ] Shut down from the start menu: you see the **BugOS shutdown screen** with big tiles; "Cancel" takes you back
- [ ] Rather have the KDE menu? Settings → Display and appearance → Start menu: turn the BugOS start menu off and on again
- [ ] The taskbar and desktop are **locked**: right-click an empty spot on the desktop, the taskbar, the start button, the clock and the quick menu. Nowhere "Enter Edit Mode", "Add Widgets…" or "Configure…". The desktop menu ends with "Display settings" and "Change background", the clock's with "Adjust date and time" and "Notification settings", the quick menu's with "Wi-Fi and internet", "Sound settings" and "Open Settings"; each opens the right page in Settings
- [ ] Everyday things still work while it is locked: right-click a running app on the taskbar → "Pin to Task Manager", drag the pinned apps into another order, unpin one; drag a file from Files onto the desktop, move it, rename it (F2); right-click an image → "Set as Wallpaper"; click the clock (the calendar opens and closes again)
- [ ] **Who wrote it**: a message in Discord, Telegram or Firefox (a website that may send notifications) has the picture of the
      sender on its card, with round corners. Under the bell the app's own icon is above its messages
- [ ] **Quiet during games and movies** (Settings > Sound and notifications > Notifications, on by default): play a game in fullscreen (or F11 on a video) and send `notify-send Test` from another terminal: no popup; it is in the notification centre. `notify-send -u critical Test` still shows. Leave fullscreen: one card "Notifications were paused" with the number missed. With game mode on and **Let calls through** on, a call from Discord rings in fullscreen; with game mode off it follows Notifications > Priority notifications > Incoming calls. With a second screen: a fullscreen video on one screen quiets popups everywhere. A notification with a sound (a chat message in KDE Connect or Telegram, or a finished copy in Files) is silent too while popups wait, here and with Do not disturb, and you hear it again afterwards; the film or game itself stays audible (`journalctl --user | grep "notifications: sounds"`)
- [ ] **Taskbar: never stuck away** (the owner's PC, Settings → Taskbar → Hide automatically: Smart): install a small Windows program (Notepad++), start it, then uninstall it from My apps. Afterwards the bar comes back at the bottom edge and with the Windows key, every time. Start a game in fullscreen (a Steam game, or F11 in a video): the bar is gone; the Windows key brings Start and the bar; click back into the game and the bar goes away again; Alt+Tab to another window and the bar is back. Repeat with the setting on Never and Always
- [ ] **Taskbar: drag to reorder** (the BugOS desktop): press a pinned app and drag it left or right. It follows the mouse and the other icons slide aside smoothly; let go and it stays there. Sign out and in: the order is kept (`~/.config/bugos/taakbalk`). Drag an open app that is not pinned between pinned ones: it stays there until you close it. A click that moves the mouse only a few pixels still opens the app (no accidental moves); right-click and middle-click (new window) work as before
- [ ] **Taskbar: window previews (beta)** (the BugOS desktop): open two Files windows and one Firefox window. Hover Files on the taskbar: after a short moment a card appears above it with both windows side by side, each with its title, the Files icon and a live picture that moves (play a video in Firefox and hover Firefox: the picture plays along). Move to Firefox while the card is open: its card comes at once. Move up onto the card: it stays open; move away from the button and the card: it closes after a moment
- [ ] Window previews, actions: click a picture: that window comes to the front and the card closes. Hover a picture: a close button appears top right; click it: only that window closes (an unsaved document asks first, as usual), the card shrinks to the windows left. Middle-click a picture: the same. Press the taskbar button itself: the card goes away and the button works as before (activate, minimize). Right-click the button: the menu, no card through it
- [ ] Window previews, edge cases: a minimized window shows its picture or else the app icon large; a pinned app without windows shows only its name (a tooltip), no card; ten windows of one app: smaller cards, all on screen; on a second screen the card appears above that screen's taskbar; at 125 % on the owner's 5120x2160 screen the text, icons and pictures are sharp and a card's picture keeps the window's shape (a wide window: a wide picture, no stretching). A password manager window that asks not to be captured shows the icon, never its contents. No live pictures, only icons? `journalctl --user -b | grep 'live window thumbnails'` says why: the PipeWire QML module or ScreencastingRequest is missing, or KWin started no stream for three windows (then check that `bugos-shell.desktop` lists `zkde_screencast_unstable_v1`, sign out and in after an update, and that `systemctl --user status pipewire` runs)
- [ ] Window previews, streams stop (the owner's PC, RX 9070 XT): run `pw-top` in a terminal on the side. Hover an app with three windows: three KWin video streams appear while the card is open, and all of them are gone within a second after the card closes; open Start while a card is up: the card and its streams go. A game running in fullscreen keeps its frame rate while you Alt+Tab out and hover the taskbar (MangoHud or the performance overlay). Hovering apps back and forth for a minute: `bugos-shell` stays below a few % CPU in Task Manager and its memory does not keep growing
- [ ] **Quick menu: brightness on a desktop** (the owner's PC, OLED over DisplayPort, DDC/CI on in the monitor's menu): `ddcutil detect` lists the monitor without sudo, and `busctl --user get-property org.kde.ScreenBrightness /org/kde/ScreenBrightness org.kde.ScreenBrightness DisplaysDBusNames` lists at least one display. Open the quick menu: a brightness slider under volume; drag it: the monitor follows within a second, without an on-screen indicator; open the quick menu again: the slider shows the value you set. Settings → Display shows the same value. Turn DDC/CI off in the monitor's menu and sign out and in: the slider is gone (no dead slider)
- [ ] **Desktop: select with a rectangle** (the BugOS desktop, a few files on it): drag on an empty part of the desktop: a translucent red rectangle follows the mouse and every icon it touches is selected. Let go: the icons stay selected. Hold Ctrl (or Shift) and drag again: the new icons are added. Press Esc while dragging: the rectangle goes and the selection is what it was. Click an empty spot: nothing is selected. Ctrl+click adds or removes one icon, Ctrl+A selects all. Drag one of several selected icons: they all move and keep their places after signing out; drop them on a folder: they all go in. Right-click one of them: Open, Show in Files, Delete for all of them
- [ ] **Desktop: the keyboard** (the BugOS desktop, a few files on it): click an empty spot, then use the arrow keys, Home, End and the first letter of a name: the icon you are at is selected and has a white ring with a dark edge. Shift+arrow adds one, Ctrl+arrow only moves the ring, Space selects. Enter opens, Delete puts in the trash, the menu key opens the icon's menu. F2 asks for another name, with the keyboard already in the question; the icon stays in its place
- [ ] **Pin to Start** from the taskbar and the desktop: right-click an app on the taskbar: "Pin to Start" / "Unpin from Start" next to "Pin to taskbar"; the tile appears or disappears in the start menu. Right-click a shortcut to an installed app on the desktop: "Pin to Start" and "Pin to taskbar" (or Unpin)
- [ ] **USB stick notification**: plug in a USB stick: within two seconds a notification "USB stick connected — 'Name' (16 GB)" with an **Open** button; Open (or a click on the card) opens the stick in Files, also when it was not opened yet. A stick with two partitions gives one notification; an SD card says "SD card connected", an external drive "External drive connected". Pull the stick out before clicking: the notification goes away. No notification for sticks that were already in at sign-in, for the stick BugOS runs from (live), or for drives inside the computer
- [ ] Menus and pop-ups (start menu, quick menu, calendar, notification centre, right-click menus) fade in quickly; notifications slide in from the right; taskbar icons shrink a little while pressed. Nothing feels slow
- [ ] **Files, zoom** (on the 5K2K screen at 200 %): Ctrl + mouse wheel over the tiles makes them bigger and smaller in small steps, from small icons to extra large; Ctrl+Plus, Ctrl+Minus and Ctrl+0 (back to normal) do the same, and so does the slider with − and + under View > Icon size (View is under "..."). In the list view it makes the rows and icons taller, in the columns the rows and the columns. Each view keeps its own size; close Files and open it again: the same sizes. Photos, PDFs and videos stay **sharp** at every size (no blurry, blown-up thumbnails), also right after zooming in (the old picture stays until the sharp one is there)
- [ ] **Files, Pin to Start**: right-click a folder → "Pin to Start", open the start menu: the folder is a tile there, a click opens it in Files; right-click the tile → "Unpin from Start". The same with a file (it opens in its app) and with an app in /usr/share/applications or ~/.local/share/applications (the same tile as pinning it from the start menu). For an app also "Pin to taskbar" / "Unpin from taskbar": the icon appears on the taskbar within a few seconds. A pinned file on a USB stick: take the stick out, the tile is gone; put it back, the tile is back
- [ ] **Files, Windows keys**: Ctrl+L (or Alt+D, or a click next to the folder names at the top) shows the path as text, selected; type `~/Downloads` and Enter goes there, a wrong path says so, Esc puts the path back. Alt+Enter opens Properties, Ctrl+N a second Files window, F5 refreshes, Alt+Up goes one folder up, F2 renames
- [ ] **Files, moving like Windows**: drag a file onto a folder on the same drive: the cursor says Move, the folder tile lights up, and the file moves (Ctrl: copy, Shift: move). Drag it onto a USB stick in the sidebar: it copies. Drop on Home or a pinned folder in the sidebar, and on a piece of the path at the top: they light up and take it. Drop a file where the same name is already: a question with Replace (the old one goes to the trash), Skip and Keep both, and 'Do the same for the next N'; a folder onto a folder offers Merge. After a move or copy the message has Undo (Ctrl+Z works too): a move goes back, a copy goes to the trash. Right-click a file: Move to / Copy to with recent and common places and 'Choose a folder…'. Copy a few GB to a USB stick: the message shows 'Copying 1 of 3 · 1.2 GB of 4.8 GB · about 2 minutes left' and Stop works
- [ ] For advanced users: `bugos-panel bewerken aan` unlocks (a notification says how to lock again; KDE's "Add Widgets…" is back, also after signing out and in), `bugos-panel bewerken uit` locks again
- [ ] Coming from an older BugOS where you set the battery or network icon in the system tray to "Always shown": after the update it is still there, next to the quick menu. Turning the quick menu off (Settings → Appearance → Taskbar) brings back all KDE tray icons, turning it on again puts the quick menu back
- [ ] Start the "try it first" stick: does the welcome screen appear with "Try first" and "Install BugOS"?
- [ ] Is there no "Aurora" or "Fedora" anywhere on the stick (no "Welcome Center", one install button, English texts (or your chosen language))?
- [ ] With an **offline** stick (`iso.yml` with "offline" on): install BugOS **without internet** (cable out, Wi-Fi off): does it work, and does BugOS start afterwards?

### The new design

- [ ] Do you see the BugOS bug while the computer starts (before you sign in)?
- [ ] Does the sign-in screen have the dark Stip background?
- [ ] After signing in, do you see the BugOS splash screen (logo with three dots)?
- [ ] Is the background light in light mode and dark in dark mode?
- [ ] Does the text look neat everywhere (the Inter font)? Are there no strange or too-small letters?
- [ ] Lock the screen (Windows key + L): do you see the Stip background?
- [ ] BugOS Switch on Windows: is the window sharp, also when Windows is set to 125% or 150%?
- [ ] The mouse pointer is the BugOS one (ink with a white outline) everywhere: on the desktop, in Firefox, in a
      GTK app, in a Windows program, on the sign-in screen and on the lock screen. Hover a link (hand), a text field
      (I-beam) and a window edge (resize arrows); start an app and watch the red busy ring turn smoothly
- [ ] Shake the mouse quickly: the pointer grows for a moment and stays sharp. Settings > Easier to see > Bigger
      pointer: it gets bigger everywhere, and smaller again when you turn it off
- [ ] Dark mode: the background is deep black with cards clearly lighter, text easy to read, no blue or purple tint,
      tooltips dark (not a bright block)
- [ ] Settings > Display and appearance > Appearance > **True black (OLED)** in dark: the desktop, the BugOS apps, KDE
      apps (after reopening them), the title bars and the Terminal turn pure black; turn it off and it goes back.
      Turned on while in light: nothing changes until you pick Dark
- [ ] After the update, at the next login: True black is on by default (in dark everything is black at once). Turn it
      off, log out and in again: it stays off
- [ ] True black, with the BugOS wallpaper: the desktop at once shows the Dot on pure black, and the taskbar, start
      menu, right-click menus, calendar, notifications, window previews, volume OSD, Alt+Tab, the overview (Meta+W),
      the logout screen and the lock screen are pure black behind their content, with their edges still visible.
      With a photo of your own as wallpaper, the photo stays. Turn true black off: the dark Dot comes back at once
- [ ] Text has no red or blue edges (zoom in on a photo of the screen), also on an OLED monitor
- [ ] Opening and closing a window fades and grows a little (not a jump), switching pages in Settings fades softly
- [ ] **The app icon in the title bar**: every window has its app's icon on the left, then the title, like Windows 11.
      Files says `Documents` (not `Documents - Files`), Photos the photo's name, PDF reader the file's name, Terminal
      the tab's name (never `Terminal – Terminal`), Settings, Store and Task Manager their name once. The icon is the
      same as in the start menu (Windows programs: the Windows icon, Cloud backup: the backup icon), vertically centred,
      sharp at 100 %, 150 % and 200 %, in light, dark and true black. Also on a dialog (Save as, a question from BugOS,
      the password window) and on Firefox, a KDE app and a Windows program
- [ ] Click the title bar icon: KWin's window menu opens (Move, Resize, Keep above, Close …); a double-click does not
      close the window (a decision, see STANDALONE.md). Right-click a taskbar button of an app with one document open:
      the menu starts with the app's name, not the file name; hover it: the preview card shows the icon and the title.
      A window with a generic (Wayland) icon: the KWin debug console (`qdbus6 org.kde.KWin /KWin
      org.kde.KWin.showDebugConsole`) shows its desktop file name, which must match a file in /usr/share/applications
- [ ] **The BugOS title bar (Settings first)**, with the BugOS window decoration (`org.bugos.decoration`, the
      default): Settings has one 38 px bar with Back, the title, the search field and minimize, maximize and close,
      and no KWin bar above it. Drag the bar: the window moves; double-click it: it maximizes and back. Right-click
      empty bar space near the close button: KWin's window menu opens. **Known limit:** today it opens at the
      window's top-left corner, not under the pointer; note where it opens. Pick Aurorae in the KDE settings: the bar
      shows without window buttons under KWin's bar
- [ ] **The focus ring is only for the keyboard**: open Cloud backup, Videos, Settings and a question from BugOS. No
      button has a red ring when the window opens. Press Tab: the red 2 px ring appears and moves with Tab and
      Shift+Tab. Click a button: the ring goes away. A text field still shows its red edge while you type in it.
      `tools/test_design_rules.py` checks this offscreen for every app, together with the palette, one surface, one
      red button and the shared app name (see `docs/DESIGN-AUDIT.md`)

### On real hardware (a virtual PC can't do this)

A virtual PC has no graphics card, Wi-Fi, Bluetooth, printer or second screen. These checks need a real computer.
Write down what you see; a photo of the screen helps when something is wrong.

**Graphics card and installing**
- [ ] Nvidia version on a PC with Secure Boot: after installing, the blue **MOK Manager** screen appears; with the password `bugos` BugOS starts, and games use the Nvidia card (Steam > a game > FPS counter in game mode)
- [ ] BugOS for Nvidia from before 30 December 2026, updated to a version with the new base (kernel and driver from Universal Blue's
  driver image), Secure Boot on: it starts without a new question about a key, `uname -r` and `nvidia-smi` show a newer kernel and
  driver than before, sleep and wake work, a game uses the card, and on a laptop the second graphics card still switches off
- [ ] BugOS on Fedora 44, updated to BugOS on Fedora 45: the start-up screen, signing in, your theme and your apps are as before; a
  Windows program that was installed already still starts; **Captures** saves a clip; going back to the previous version works
- [ ] Normal BugOS on a PC with an Nvidia card (GTX 16 or RTX) and Secure Boot: Store > Drivers > **Switch** says that there is a key to add, asks for the password when the download is done, and gives the steps. After the restart the blue **MOK Manager** screen waits for you; with those steps BugOS for Nvidia starts and Drivers says "The Nvidia driver … is working"
- [ ] The same, but choose **Continue boot** on the blue screen: Drivers says that Secure Boot blocks the driver, and **Add key** gets the blue screen back
- [ ] Install from a real USB stick: the installer shows a percentage that goes up, and the time it says ("20 to 40 minutes") is about right. Note how long it really took and whether it was a USB 2 or USB 3 stick
- [ ] The time zone is already right for your language (Dutch: Europe/Amsterdam); after the restart the clock shows the right time
- [ ] At the end you get a BugOS window with **Restart now**, in the language you chose
- [ ] A PC with a Windows drive that uses **BitLocker**: BugOS warns you before installing, and Enter means "Stop"

**Windows apps in a virtual machine** (Beta; virtualization on in the firmware, your own Windows 11 **Pro** .iso)
- [ ] Settings > Apps and gaming > **Windows apps** is there, with Beta. With SVM/VT-x off in the firmware the
      **Virtual machine** part is gone and `journalctl -t bugos-settings` says why
- [ ] On that page: **Choose file…** installs a Windows program, which then shows under **Installed** with **Open** and
      **Uninstall**. Under **Advanced** one component can be added
- [ ] **Set up** with your .iso (note its language): no password asked, a percentage while the disc image is copied,
      then "Installing Windows". **Show screen** shows Windows booting from the disc without "Press any key" stopping
      it, and the install asks nothing. Note how long it took until the page said **Stopped**, and whether a
      notification came. `virsh -c qemu:///system list --all` works without sudo
- [ ] `ls /var/lib/libvirt/images` has only `bugos-windows.qcow2` left (the .iso and the answer disc are gone)
- [ ] **Start**, then **Windows desktop**: you are signed in with the account you chose, in your language, with the
      right time. Clipboard and sound work; `\\tsclient\home` shows your Home folder
- [ ] **Find apps** lists the programs in Windows' Start menu with their icons; the ticked ones appear in BugOS's Start
      with an icon, and each opens in its own window (no Windows desktop around it), grouped in the taskbar. Two apps at
      once: both stay open
- [ ] A Windows app from Start while Windows is off: one notification, then the app's window (note how long)
- [ ] Double-click an Office or Adobe installer (`OfficeSetup.exe`): the window says it needs Windows, **Run in
      Windows** runs it in the VM, and the installed program lands in Start. An installer that fails with Wine offers
      **Run in Windows** in its error. Note any SmartScreen question in Windows
- [ ] Memory and Processors change while stopped and Windows sees them; **Stop** shuts Windows down cleanly
- [ ] **Remove virtual machine**: `virsh list --all` is empty, the Windows apps are gone from Start and My apps, the
      taskbar still works
- [ ] On a PC updated from an image without libvirt (not a fresh install): Set up works too (`/var/lib/libvirt` made
      by tmpfiles)

**Graphics card tuning and upscaling** (an AMD RDNA 3 or RDNA 4 card; the owner's RX 9070 XT is the reference)
- [ ] Settings > Apps and gaming > **Graphics card** opens without a password and shows the card name and driver. An
      Intel PC, or Nvidia on nouveau, shows no Performance tuning section at all.
- [ ] **FSR 4 upgrade** on, **Restart Steam**: a game with FSR 3.1 (for example Cyberpunk 2077) under GE-Proton offers
      FSR 4; `PROTON_FSR4_INDICATOR=1` in the game's launch options shows the watermark. Off removes
      `~/.config/environment.d/80-bugos-upscaling.conf`
- [ ] **Power limit** to the minimum, **Apply**, password, **Keep changes**: `lact cli` or `sensors` shows the lower cap
      while a game runs. Apply again and click nothing: after 15 seconds the old value is back ("Reverted.")
- [ ] **Advanced tuning > Turn on…**, restart: `cat /proc/cmdline` has `amdgpu.ppfeaturemask=0xfff7ffff` (or your
      mask with bit 14), the Fan curve, GPU clock offset and Voltage offset rows appear. Note `cat /proc/sys/kernel/tainted`
      and check that Gaming > **Ready for anti-cheat?** still says the drivers are fine. **Turn off** and restart: the
      argument is gone, or your own mask is back as it was
- [ ] A PC or laptop with only the graphics inside an AMD processor: no **Advanced tuning** row. Ryzen 6000 or newer:
      **Advanced** holds **Max GPU clock**; lower it, **Apply**, **Keep changes**: a game's clock in MangoHud stays
      under it, `cat /sys/class/drm/card*/device/power_dpm_force_performance_level` says manual, and auto again after
      **Reset**. Ryzen 4000 and 5000: no Performance tuning section at all
- [ ] A laptop with a second AMD card: do nothing for ten seconds, so that it sleeps
      (`cat /sys/class/drm/card*/device/power/runtime_status` says suspended), then open **Graphics card**: its rows are
      there with your values and **Apply** is off. The card sleeps again a few seconds later, with the page still open.
      Change the **Power limit** and click nothing at the question: after 15 seconds the old value is back
- [ ] A custom fan curve: the fans follow it (`sensors`, fan1_input), "Now: … °C · … RPM" updates every two seconds
- [ ] A custom fan curve with every point at 100 % and **Zero RPM** on, idle at about 40 °C: 0 RPM is expected (the
      firmware keeps the fans stopped below the zero RPM stop temperature). `journalctl -t bugos-gpu` has a
      `sysfs readback` line after Apply: the firmware fan curve must match the points you set; a `MISMATCH` line says
      what did not reach the card. Zero RPM off and Apply: the fans spin up at once.
      `cat /sys/class/drm/card*/device/gpu_od/fan_ctrl/fan_curve` shows the same points (53 % stays 53 %)
- [ ] Unclean shutdown with tuning on (hold the power button): after the restart a notification **Graphics card settings
      reset** with **Settings**, the page shows the same line, Help lists "Settings were reset after a crash", and
      `/var/lib/bugos/gpu/config-<date>.yaml.failed` holds the old LACT config
- [ ] Escape hatch: add `bugos.gpu=default` to the kernel command line in the start-up menu (press `e`): lactd does not
      start (`systemctl status lactd` says the condition failed) and the card runs at driver defaults. The page shows
      those, with "Your tuning is not in use: started with bugos.gpu=default." above them. After a normal restart your
      values are back, without that line (a line without a reason then means that the driver reports a value in another
      way than it was set: `journalctl -t bugos-gpu` names it)
- [ ] With a fan curve kept, **Advanced tuning > Turn off…** and restart: "Your tuning is not in use: Advanced tuning is
      off." (or "Part of your tuning…" when the power limit is still set)
- [ ] **Reset** asks first and puts everything back; `systemctl is-enabled lactd` says disabled again, and
      `cat /sys/class/drm/card*/device/gpu_od/fan_ctrl/fan_zero_rpm_enable` shows the card's default again.
      `journalctl -t bugos-gpu` has one line per apply, confirm, revert and reset
- [ ] Game mode on, then check that the power limit you set stays (`power-profiles-daemon` must not overwrite it)
- [ ] Task Manager > Performance > Graphics card shows **GPU temperature**

**Graphics card tuning on Nvidia** (BugOS for Nvidia, a GeForce RTX card on the nvidia driver 520 or newer; write down
the card, the driver from `cat /sys/module/nvidia/version` and whether it is a desktop or a laptop)
- [ ] `ls /usr/lib64/libnvidia-ml.so.1` exists; `systemctl is-enabled lactd` says disabled before anything is tuned
- [ ] The first visit to **Graphics card** asks no password. `journalctl -t bugos-gpu` has one `probe 10de:…` line with
      the driver, power range, fan range and offset ranges; compare them with `nvidia-smi -q -d POWER` (Min/Max/Default
      Power Limit). `systemctl is-active lactd` says inactive again afterwards and `/var/lib/bugos/gpu/nvml.json` exists
- [ ] The page shows **Power limit** ("Default … W"), **Fan** and **Advanced** ("GPU and memory clock"); no Zero RPM,
      no Voltage offset and no **Advanced tuning** unlock row. The DLSS upgrade row is under Upscaling
- [ ] **Power limit** lower, **Apply**, password, **Keep changes**: `nvidia-smi -q -d POWER` shows the new Current Power
      Limit while a game runs. Apply again and click nothing: after 15 seconds the old limit is back ("Reverted.")
- [ ] **Advanced > GPU clock offset** +100 MHz and **Memory clock offset** +500 MHz, Apply, Keep: `lact cli` (as root)
      or LACT's journal (`journalctl -u lactd`) shows the offsets on P-state 0; a game's clock in MangoHud is higher.
      Restart: the offsets come back (lactd runs now and re-applies them)
- [ ] **Fan > Custom curve**: the curve starts at the card's minimum + 1 %, "Now: … °C · … %" updates every two
      seconds and `nvidia-smi --query-gpu=temperature.gpu,fan.speed --format=csv` follows the curve. **Automatic** gives
      the fans back to the driver (the fans may stop at idle again)
- [ ] A laptop with Intel or AMD graphics and an Nvidia card: the page opens on the Nvidia card and the chooser shows
      both; the integrated graphics has no Performance tuning section. Power limit and Fan are
      usually hidden on laptops (NVML reports none); note which rows appear
- [ ] Driver older than 520 (if one is at hand): no Fan row, the rest works
- [ ] Unclean shutdown with Nvidia tuning on: the same reset, notification and Help line as on AMD; after a driver
      update the first visit reads the limits again (a new `probe` line in the journal)
- [ ] **Reset**: `nvidia-smi -q -d POWER` shows the default limit again, the offsets are 0, the fans automatic, and
      `systemctl is-enabled lactd` says disabled

**Phone Link and Nearby sharing** (beta; Settings > Devices > Mobile devices and Devices > Nearby sharing;
an Android phone with the KDE Connect app on the same Wi-Fi, and a second PC with BugOS or KDE Connect)
- [ ] Both pages are there; with both off, `pgrep kdeconnectd` finds nothing and `busctl --user call
      org.kde.kdeconnect /modules/kdeconnect org.kde.kdeconnect.daemon announcedName` fails (no activation)
- [ ] **Phone Link** on as an administrator: no password prompt (as a standard account: an administrator's password
      is asked, `pkcheck --action-id org.bugos.firewall.phone-link --process $$` says so); `systemctl --user status bugos-phone-link` is active with the agent;
      `firewall-cmd --zone=FedoraWorkstation --list-services` lists `bugos-phone-link`, `--zone=public` does not;
      Settings > Firewall shows the rule as "Phone Link" and kdeconnectd as "Phone Link"
- [ ] Settings > Firewall > Apps listening for connections, with a second account signed in that runs a listening
      app (`python3 -m http.server`): that app shows as its port only, without its name; your own apps and system
      services keep their names
- [ ] **Add a phone**: the phone shows up, Pair, the same code on both screens, accept on the phone; the phone's card
      shows "Connected · NN% battery"
- [ ] A notification on the phone (a message) shows in BugOS's notification center from "Phone Link", and its card has the
      picture that the phone shows with it
- [ ] **Shared clipboard**: copy on the phone, paste on the PC and the other way; the switch off stops it
- [ ] **Send files** (Settings, and right-click > **Share** in Files): the picker lists the phone, shows progress
      and Cancel; Cancel stops a big file; the file arrives on the phone
- [ ] Send a photo from the phone: it lands in Downloads (or the folder chosen under Nearby sharing) and "File
      received" has Open and Open folder, both work
- [ ] **Ring my phone** rings; **Browse phone files** opens the phone's storage in Files (allow it on the phone first)
- [ ] **Use as a remote**: the phone's touchpad moves the pointer, presenter mode goes to the next slide
- [ ] Phone Link off with Nearby sharing on: the phone's notifications and clipboard stop, the phone cannot pair or
      share; Phone Link on again: everything as it was, without pairing again
- [ ] **Nearby sharing**, My devices only: a second PC that asks to pair is declined (journal: `journalctl -t
      bugos-phone-link`, "declined by the settings"); Everyone nearby: it can pair, and Share sends to it
- [ ] Rename this PC under "Discoverable as": the phone and the other PC show the new name
- [ ] Switch the Wi-Fi connection's zone to public (Settings > Firewall): Phone Link says "Blocked by the Firewall
      on this network" with a link; the phone cannot connect. Back to the home zone: it works
- [ ] Both off: the daemon stops and `bugos-phone-link` is gone from every zone
- [ ] Classic Plasma session: transfers show Plasma's own progress; no second "File received"

**Captures** (Settings > Apps and gaming > Captures; best on the owner's PC with a game in Steam)
- [ ] `gpu-screen-recorder --version` prints the pinned version; `getcap /usr/bin/gpu-screen-recorder` prints nothing
- [ ] **Record what happened** on: KDE's screen chooser appears at once and its title names Captures (the portal reads
      the app id from the `app-bugos\x2dcaptures-*.scope`); Cancel turns the switch off again. After choosing a screen,
      sign out and in: no second question (restore token)
- [ ] `systemctl --user status 'app-bugos\x2dcaptures-*.scope'` shows the recorder; stopping the service ends the scope
      (BindsTo) and the recorder gets its stop signal (KillSignal) instead of being killed. No new recorder starts then,
      nor at sign-out: `journalctl --user -t bugos-captures` has no `start replay` between the end of one session and
      the `started` of the next
- [ ] In game mode, **Win+Alt+G** saves "Clip <date> <time>.mp4" in Videos > Captures and shows "Clip saved" with a
      thumbnail, Open and Show in folder, also with do not disturb on. With replay running, `notify-send test` still
      pops up; `journalctl --user -b | grep 'notifications: .*Inhibit'` says the portal's Inhibit was ignored
      (app id) or lifted (no app id, when the buffer started)
- [ ] **Win+Alt+R** starts a recording: the tray shows "Recording 0:01" and counts; a click on it stops and saves.
      Settings > Keyboard lists both shortcuts, and in System Settings > Shortcuts Spectacle no longer has Win+Alt+R
- [ ] On battery (laptop) the replay buffer pauses unless **Record on battery power** is on; sleep and wake: the buffer
      stops before sleep and starts again after. `systemd-inhibit --list` shows "Captures" only while a recorder runs
- [ ] A plain recording (replay off): "Recording saved" says its length ("0:42"), not the file name
- [ ] Start a recording and fill the disk to under 1 GB free (`fallocate -l <size> ~/fill`): within a few seconds
      "Recording saved", "Stopped because the disk is almost full.", and the file plays to the end. Win+Alt+R again:
      "Not enough free space for captures." (Remove the file `~/fill` afterwards.)
- [ ] End the recorder by force during a recording (`pkill -KILL -f gpu-screen-recorder`): "The recording stopped and
      couldn't be saved.", and its file is in the trash, not in Videos > Captures
- [ ] With 120 fps, Very high, game audio on, microphone off and the cursor on: turn **Record what happened** on, then
      ignore the screen chooser. The switch stays usable and shows "Starting…"; after 90 seconds it turns off with
      "Screen capture wasn't confirmed." Turn it on again and choose the screen: it stays on. Turn it off and at once
      on again: it ends on, without "busy". `journalctl --user -u bugos-captures` (or `-t bugos-captures`) has the
      recorder's start, whether a restore token was saved (`gave no restore token` is a warning: the chooser comes back at
      every sign-in) and the exit reason (`timeout`, `denied`, `stopped`, `failed`)
- [ ] Task Manager lists the recorder under background as "Captures" and protects it from End task (Settings >
      Captures turns it off)

**Console mode (beta)** (the owner's PC: RX 9070 XT, 5120x2160 HDR OLED; Steam from Flathub; the SDDM login screen)
- [ ] Settings > Apps and gaming > **Console mode** shows the card, DP-1, **Resolution** 5120 × 2160 (recommended), HDR
      off and Start in Console mode off. **Switch now** > **Switch**: the desktop signs out and Steam's controller UI
      starts full screen at 5120x2160, 21:9 without black bars (also when the desktop runs at a lower resolution).
      `journalctl -t bugos-console | grep display` shows `SCREEN_WIDTH=5120 SCREEN_HEIGHT=2160` and
      `journalctl --user -u gamescope-session-plus@bugos-steam` shows gamescope started with `-W 5120 -H 2160`.
      A game whose own resolution is 16:9 still gets black bars: set the game's resolution to 5120x2160 in the game, or
      Steam > the game > Properties > Game resolution
- [ ] **Resolution** > 3840 × 2160, switch: Console mode runs at 3840x2160; back to 5120 × 2160 (recommended)
- [ ] Steam > Power > **Switch to Desktop** comes back to the desktop. Do 20 round trips (Settings, the Start menu entry
      **Console mode**, Steam): never a loop, never a black screen, `journalctl -t bugos-console` has a line for each step
- [ ] HDR on, play an HDR game in Console mode, switch back: the desktop's colours are right (no washed-out or dark
      picture). If not, `journalctl -t bugos-console` shows which display properties were reset
- [ ] Steam > Power > **Sleep** in Console mode, wake the PC: Steam comes back; Restart and Shut down from Steam work
- [ ] Make Console mode fail twice: from a TTY run `flatpak kill com.valvesoftware.Steam` within 20 seconds of each
      start. The next sign-in is the desktop with "Console mode couldn't start" and **Details**
- [ ] Ctrl+Alt+F3 gives a text console while Console mode runs; Ctrl+Alt+F1 (or F2) goes back
- [ ] Sign in to **BugOS classic**, switch to Console mode, Steam > Power > **Switch to Desktop**: back in BugOS classic
- [ ] Open a document with unsaved changes, **Switch now**, choose Cancel in the app's save question: after 2 minutes a
      notification says the switch stopped, and the Console mode page is usable again
- [ ] Hold the power button within 20 seconds of a switch to Console mode starting: the next boot shows the sign-in
      screen (no automatic sign-in)
- [ ] With the performance overlay on (Gaming and coding), Steam's Quick Access Menu > Performance overlay levels work
      in Console mode and the overlay is drawn once
- [ ] **Start in Console mode** on (password asked), restart: the PC signs in to Console mode; off again: the desktop
- [ ] While Console mode runs, `bugos-updates nu` from a TTY says "Console mode is on. Update from the desktop." and
      no automatic update starts (`systemctl status rpm-ostreed-automatic` waits)
- [ ] An Nvidia PC (beta): the page says "May stutter on Nvidia"; write down whether Console mode starts and how smooth
      it is

**Add my other games to Steam (beta)** (Settings > Apps and gaming > Console mode; Steam signed in at least once;
some games in Heroic, Lutris, a Flatpak game such as SuperTuxKart, and a Windows game installed with BugOS)
- [ ] Close Steam, turn on **Add my other games to Steam**: the line says "N games in Steam". Start Steam: the games are
      in the library under Non-Steam, with their covers where Heroic or Lutris had them. Your own non-Steam shortcuts
      are still there, unchanged and in the same order
- [ ] With Steam open, turn it on: the line says "added when Steam closes". Quit Steam (Steam > Exit): within ten seconds
      the line says "N games in Steam", and the games are there when you start Steam again. With Steam open, turn it off:
      "removed when Steam closes", and they are gone after that. `journalctl -t bugos-steam-shortcuts` has both
- [ ] Flatpak Steam: start each kind of game from Steam on the desktop and in Console mode (a Heroic game, a Lutris
      game, a Flatpak game, a BugOS Windows game). Each starts; `journalctl --user -u bugos-steam-games` has a line per
      start. A game BugOS did not add cannot be started through the folder (`ls /run/user/$UID/bugos-games/requests`
      stays empty)
- [ ] Flatpak Steam: press **Stop** in Steam while such a game runs, one of each kind: the game closes (one that does not
      react, after ten seconds) and Steam shows Play again. Start it again: it keeps running
- [ ] Turn it off with Steam closed: BugOS's shortcuts are gone, yours are still there;
      `~/.local/share/flatpak/overrides/com.valvesoftware.Steam` no longer has the bugos-games line
- [ ] Uninstall a game in Heroic, sign out and in: its Steam shortcut is gone

**Controllers (beta)** (Settings > Devices > Controllers; try what you have: an Xbox controller over USB and over
Bluetooth, a DualSense or DualShock 4, a Switch Pro Controller, an 8BitDo pad; write down which worked)
- [ ] With no controller connected the page says "No controllers connected", with **Pair a controller** (opens
      Bluetooth). Plug in a controller: within 5 seconds it is listed with USB and, where the driver reports it, its
      battery; a Bluetooth controller shows "Bluetooth · battery N%" and, switched off, "Not connected"
- [ ] With Steam running, the list does not show the controller twice (Steam Input's virtual pad is hidden;
      `journalctl -t bugos-controllers` says so)
- [ ] **Test**: every button, the D-pad, both sticks and both triggers light up in the drawing; **Vibrate** rumbles the
      controller (Xbox, DualSense, DualShock 4); a pad without rumble has no Vibrate button. Unplug it while the test is
      open: "The controller is no longer connected."
- [ ] **Controller overlay** on, Guide button **Press**: in a game (not from Steam, e.g. a Heroic or Lutris game, and on
      the desktop) the Xbox, PS or Home button opens the overlay on the left, above a fullscreen game. The D-pad and
      left stick move, left and right change Volume (and Brightness on a laptop), A chooses, B or Guide closes. The game
      does not react while the overlay is open, and gets the controller back at once when it closes (note which
      controllers the game still sees through hidraw, e.g. a DualSense in a Proton game)
- [ ] In the overlay: **Save clip** with Record what happened on saves a clip ("Clip saved"); **Screenshot** puts a PNG
      in Videos > Captures without the overlay in it; **Game mode** switches it; **Close game** asks for A again, then
      the game closes (a game that ignores it is ended after 5 seconds)
- [ ] Guide button **Hold**: a short press does nothing, holding it about half a second opens the overlay. Guide plus
      another button (Steam's chords) never opens it
- [ ] With a Steam game (or a non-Steam game started from Steam) in front, the Guide button opens Steam's overlay and
      not BugOS's; in Console mode only Steam's. Turn **Controller overlay** off: the Guide button does nothing in
      BugOS, and **Guide button** is disabled with "Turn on Controller overlay to use this."

**Gaming mouse and device batteries** (a mouse that `ratbagctl list` shows, and a wireless headset or controller)
- [ ] Settings > Devices > **Mouse and touchpad**: the mouse's card has DPI, Polling rate and (with more than one
      profile) Profile; Buttons and DPI stages open their dialogs. Change DPI: the mouse changes within a second, and
      `journalctl -t bugos-gear` has the commit with old → new values. Unplug and plug in: the new value stayed
- [ ] A wireless mouse shows "Battery …%" in its card's heading; Bluetooth > **Other devices** lists a 2.4 GHz headset
      or controller with its battery, and nothing for a laptop battery or a Bluetooth device that is already listed

**Headset and Lighting (beta)** (a wired or 2.4 GHz gaming headset that `headsetcontrol --list` names; for Lighting the
owner's Corsair K95 RGB Platinum XT and Razer Basilisk V3 X HyperSpeed)
- [ ] Settings > Devices > **Headset** appears only with the headset plugged in (`journalctl -t bugos-settings` says why
      it is hidden without one). The card shows the headset's name and battery like `headsetcontrol -b`, and only the
      controls `headsetcontrol -o json` lists as capabilities. Sidetone, Turn off automatically, Equalizer and Lights
      change the headset within a second; the chat-mix line follows the dial within 15 seconds
- [ ] Unplug the headset while the page is open: "No headset found"; plug it in again: the card comes back
- [ ] Settings > Devices > **Lighting** appears (the keyboard's USB id is in OpenRGB's udev rules). Turn on **Lighting
      on my devices**: `systemctl --user status bugos-openrgb` is active, `ss -ltn | grep 6742` shows **127.0.0.1:6742**
      only (not 0.0.0.0), and the page lists the keyboard and the mouse
- [ ] Static, Breathing, Spectrum and Off on both devices; Brightness dims them; a device switched off in the list
      keeps its own lighting; **Match my accent colour** follows Settings > Appearance > accent colour (the next time
      you change the lighting). `journalctl --user -t bugos-lighting` says which device fell back to a static colour
- [ ] Sign out and in, and restart: the lighting comes back by itself on **every** device, also memory and motherboard
      (`journalctl --user -t bugos-lighting` names them; `bugos-lighting.service` stays active). Turn Lighting off: both
      services stop and the devices keep the last colour (their own firmware takes over after a power cycle)
- [ ] The root `openrgb.service` stays disabled (`systemctl is-enabled openrgb` says disabled)
- [ ] Memory and motherboard buses (SMBus): with Lighting off, `ls -l /dev/i2c-*` and `getfacl /dev/i2c-N` show the
      chipset's SMBus (`i2cdetect -l`: "SMBus I801" or "SMBus PIIX4") as `crw-------` root with no user ACL, while a
      graphics card's buses (`ddcutil detect`) keep your user ACL and monitor brightness still works; `/dev/port` has
      no user ACL. Turn Lighting on: an administrator's password is asked once, the SMBus gets your user ACL and RGB
      memory or motherboard lighting shows up in the list; after a restart it is still there. Cancel the password:
      USB devices still light and `journalctl --user -t bugos-lighting` says memory and motherboard need it. Turn
      Lighting off: no password, and the SMBus is root's only again (`getfacl`)

**Store: Vesktop and mods**
- [ ] Search "discord": Discord first, then Vesktop. Vesktop installs, and screen sharing with audio shares only the
      chosen app's sound
- [ ] Games > **Mods**: Limo, NOMM, r2modman, CurseForge, Modrinth App and Technic Launcher. Install r2modman: the
      download is checked against GitHub's SHA-256 (`journalctl --user | grep bugos-store-direct` shows no error), it
      starts from the Start menu and finds a game in Flatpak Steam's library

**Office documents, scanners and privacy**
- [ ] `fc-match Calibri` says Carlito, `fc-match Cambria` Caladea, `fc-match Arial` Liberation Sans. A .docx made in
      Word with Calibri opens in LibreOffice (Store) with the same page count and line breaks
- [ ] Settings > Apps > Default apps > **Presentations**: LibreOffice Impress after installing LibreOffice; without it,
      **Get an app in the Store** opens the Store's office search
- [ ] Settings > Devices > Printers and scanning > **Scanners**: a network scanner (eSCL/AirScan) and a USB scanner
      are listed once each, labelled Network or USB, no webcam; **Scan** opens Skanpage on that scanner. Without a
      scanner: "No scanners found"
- [ ] Settings > Account and privacy > Privacy and security: **Connectivity checks** off survives a restart
      (`busctl get-property org.freedesktop.NetworkManager /org/freedesktop/NetworkManager
      org.freedesktop.NetworkManager ConnectivityCheckEnabled` says false) and updates, the Store and Welcome still
      see the internet. Secure Boot and Device encryption match `mokutil --sb-state` and `lsblk -f`
- [ ] Privacy details lists every connection; each "Open" goes to its page

**Power, battery and sleep** (a laptop; the charge limit needs one that UPower supports, e.g. ThinkPad, ASUS, Framework)
- [ ] Settings > Power and the quick menu show the same power mode; changing it in one shows in the other at once
      (`busctl get-property net.hadess.PowerProfiles /net/hadess/PowerProfiles net.hadess.PowerProfiles ActiveProfile`)
- [ ] An open Settings page moves along with what you change next to it, within a second: Display with the brightness (quick
      menu and keyboard keys), Night light and Windows key + P; Notifications with Do not disturb; Power and Home with the
      charger going in and out; Accessibility with its four buttons in the quick menu; Firewall with a VPN
- [ ] In a virtual machine: Settings > Power has Sleep on **Never** until you choose a time; choose 10 min, touch nothing, and it
      sleeps after 10 minutes
- [ ] **Battery health** matches `upower -i $(upower -e | grep BAT)` (energy-full / energy-full-design); Details
      shows the cycle count when the battery reports one
- [ ] **Charge limit** on: plugged in, the battery stops at the limit and the Battery row says "plugged in, charge limit
      on" (no password asked); `cat /sys/class/power_supply/BAT*/charge_control_end_threshold` gives the same number. On a
      laptop without support the row is not there
- [ ] Charge limit on, then sleep and wake up: the number in `/sys` is still the same (`journalctl -t bugos-power` says
      "was gone after a sleep: on again" when the firmware had forgotten it). A limit that the BIOS or Windows set: the
      switch is on, with that percentage, and switching it off really lifts it
- [ ] Sleep 15 minutes and wake up: `journalctl -t bugos-sleep` has one line (state, duration, battery, residency)
      and `/var/lib/bugos/sleep-history.json` grew; no SELinux denial (`ausearch -m avc -ts recent | grep sleep`).
      A desktop on s2idle: the line has a residency percentage, or no residency when the counter is missing
- [ ] After a sleep that failed or drained the battery: Settings > Power shows one line with **Details**, and
      Troubleshoot lists **Sleep** with **Power settings**
- [ ] Power > **Battery usage (beta)**: after an hour on battery with a browser and a video, the page lists them with
      "Estimated, … Wh on battery", the browser and System on top; Last 7 days shows more. On a desktop the row and the
      page are not there. `systemctl --user list-timers bugos-battery-usage.timer` runs every 5 minutes on the laptop,
      and `~/.local/share/bugos/battery-usage/` holds one small `.jsonl` file per day (no more than 9)
- [ ] Battery usage: charging, a suspend and a restart leave no jump in the numbers (`journalctl --user -t
      bugos-battery-usage` says "sample: suspend" or "baseline")

**Removed accounts** (once in Settings > Sign-in options > Other people, once with `sudo userdel -r`)
- [ ] Set up a finger for a second account, add it to Family with a limit, let it sign in automatically, and remove
      the account: a few seconds later `sudo ls /var/lib/fprint` does not list it any more (`journalctl -t
      bugos-account-cleanup`), it is not in `/var/lib/bugos/family/policy.json`, `/etc/sddm.conf.d/50-bugos-login.conf`
      is gone, and `systemctl is-active bugos-account-cleanup.path` still says active

**Family** (beta; Settings > Account and privacy > Family; a second, standard account as the child)
- [ ] **Add a child** makes a standard account (asks for the administrator password once) and it shows under Your
      family with "No limits"; `cat /var/lib/bugos/family/policy.json` lists it
- [ ] The minute timer: `systemctl is-active bugos-family.timer` says inactive without a child, also after a restart, and
      active from the first child on. With a child `journalctl -u bugos-family.service --since -5min` shows no lines
      every minute. After **Remove from family** for the last child, or after removing that account, it is inactive again
- [ ] **Screen time**: a limit of 10 minutes for today. Sign in as the child: after 5 and 9 minutes a notification in
      the child's language ("5 minutes left", "1 minute left"); at 10 minutes the screen locks; unlocked again, the
      session ends within a minute (`journalctl -t bugos-family`)
- [ ] As the child: lock the screen (Windows key + L) for 3 minutes; those minutes do not count. Unlock and run
      `busctl call org.freedesktop.login1 /org/freedesktop/login1/session/auto org.freedesktop.login1.Session
      SetLockedHint b true`: now they do ("no lock screen runs" in `journalctl -t bugos-family`)
- [ ] The same limit with the child in **Console mode**, in a game: Steam shows the same messages over the game, "Screen
      time is up. Save your game. Console mode closes in 5 minutes." at 10 minutes, and 5 minutes later the sign-in
      screen (`journalctl -t bugos-console -t bugos-family`: "message: handed to Steam"). Not tried with a real Steam
      yet: write down whether the messages show, with Steam from Flathub
- [ ] Signing in again as the child that day is refused, and outside the allowed hours too
      (`cat /etc/security/bugos-family-time.conf`): with the right password the sign-in screen says "No screen time
      right now. You can sign in later.", with a wrong one that the password is not right. The parent can still sign
      in. Limits off: the child can sign in
- [ ] Sign-in options > Other people > the child > **Make administrator**: the question ends with "The screen time
      limits are removed.", and a second later the child is not on the Family page or in `policy.json` any more
- [ ] The Family page shows the child's screen time today ("Today 9 min of 10 min"), the same as
      `/var/lib/bugos/family/usage/<child>.json`; a suspend in between does not count
- [ ] **Family-safe DNS** on (Cloudflare for Families): `resolvectl status` shows the global DNS servers with
      `+DNSOverTLS` (opportunistic), and a known adult test domain does not load in Firefox. Firefox's own DNS over
      HTTPS can go around it (write down whether it does); router names (`fritz.box`, a printer) still work
- [ ] With a VPN that takes all DNS (or a connection with its own `~.` domain) the Family page names that connection
      under Family-safe DNS

**Accessibility** (Settings > Accessibility; rows with Beta are new)
- [ ] **Animation effects** off: windows and menus open without fading or sliding; on again: the old speed is back.
      Light mode (Gaming and coding) on: the switch is greyed with "Off while Light mode is on."
- [ ] **Pointer colour** White: the pointer turns white in every app at once; Black: back to the BugOS pointer
- [ ] **Colour filter**: each of Grayscale, Red-green (both) and Blue-yellow visibly changes the colours at once and
      stays after signing out and in; Off puts the colours back. Write down the KWin version (`kwin_wayland --version`)
- [ ] **Invert colours** and Windows key + Ctrl + I both invert the screen, and again puts it back
- [ ] **Mono audio**: a stereo test (left/right) plays on both speakers or both earbuds; off: left and right again. Row
      not there: write down `wpctl settings | grep mono`
- [ ] **Flash the screen for alerts**: a terminal `printf '\a'` flashes the screen
- [ ] **Live captions**: "Get it in the Store" opens the Store at Live Captions; after installing, the row says Open
      and captions show for a video
- [ ] **Bounce keys**, **Mouse keys** (the numeric keypad moves the pointer, 5 clicks), **Sticky keys**, **Slow keys**
      each work at once without signing out
- [ ] **On-screen keyboard** on: tapping a text field (touch screen) or clicking one shows the keyboard; off: it does
      not come any more
- [ ] **Windows key + Ctrl + Enter** starts the screen reader (Orca speaks), and again stops it; the Screen reader
      switch follows

**Screens**
- [ ] An OLED monitor (for example 5120x2160): in dark with True black, black areas are really off (no grey glow in a
      dark room), and there is no colour fringe around text; the pointer is sharp at 150% and 200% scaling
- [ ] Laptop with a TV or monitor on HDMI: Settings > Display and appearance > Display: **Extend**, **Duplicate**, **Only screen 1**, **Only screen 2**
- [ ] Choose something that gives a black screen (for example the TV on the wrong input) and touch nothing: after 15 seconds everything goes back by itself
- [ ] Choose the **main screen**: the taskbar moves along; "where is this screen" (left/right/above/below) matches where the mouse goes across
- [ ] A 4K TV or a 144 Hz monitor: the resolution and refresh rate you pick stay after a restart
- [ ] Pull out the cable while only the TV is on: the laptop screen comes back by itself
- [ ] Windows key + P still switches between screens

**Wi-Fi and Bluetooth**
- [ ] A normal Wi-Fi network: connect with the password, and once with a wrong password (you get a clear message, no KDE window)
- [ ] A school or work network (**eduroam**), if you have one: user name and password, connects; after signing out and in it connects again by itself, without asking anything
- [ ] Unplug the network cable on a PC without Wi-Fi: Settings > Wi-Fi and internet says so, and **Connect** works after plugging it back in
- [ ] Bluetooth: Settings > Devices > **Add a device**: pair a phone (you see "Do you see this code?") and headphones; afterwards they connect by themselves
- [ ] Bluetooth off with a hardware switch or key on a laptop: Settings says to switch it back on first

**Printer, sound and laptop keys**
- [ ] Settings > Devices > Printers > **Add a printer**: a network printer is found by itself; a test page prints
- [ ] A printer plugged in with USB shows up; a printer added by IP address works; a wrong address gives a clear message
- [ ] Printer settings (paper, two-sided, black and white) are kept for the next print
- [ ] Settings > Sound > **Microphone**: choose a USB headset, a webcam and a Bluetooth headset; the bar moves when you talk
- [ ] Laptop: the keys for brightness and volume show the small on-screen indicator; a nearly empty battery gives a warning
- [ ] Laptop: closing the lid and the power button do what Settings > Power says, also with a game open and game mode on

**Starting up and sharpness** (a 4K or 5120x2160 screen helps; write down the screen and the graphics card)
- [ ] Start the computer: **no start-up menu** (GRUB), only the BugOS boot screen. Hold **Shift** (or press **Esc**) right after the computer's own logo: the menu appears, with the previous BugOS version (and Windows or an older BugOS on another disk, if there is one)
- [ ] Switch the computer off at the sign-in screen (before signing in), and start it again: the menu shows by itself this once; after signing in and waiting two minutes, the next start hides it again
- [ ] Settings > Updates > **Show the start-up menu** on (asks for your password): the menu shows at every start for 5 seconds; off: hidden again. `bugos-updates startup-menu status --zin` says the same
- [ ] The **boot screen** (ladybug with three dots) is sharp and appears at the screen's own resolution, with no blurry version first and no jump in size halfway; it does not wait before it shows
- [ ] **Accessibility on the sign-in screen**: the button at the bottom right; switch on all three, sign in with the on-screen keyboard (mouse and touch), restart: they are still on. On a touch screen: does KWin's own on-screen keyboard come up as well?
- [ ] **Screen reader on the sign-in screen**: Win + Ctrl + Enter there: a voice says "Screen reader on" and, a few seconds later, "Password" and your name. Tab, a wrong password and Caps Lock are read; what you type in the password field is not. Restart: it talks by itself. Sign in: it stops, and only the screen reader of your own session (if on) talks. Again Win + Ctrl + Enter: it stops. If it stays silent: `journalctl _UID=$(id -u sddm) -b`
- [ ] **Accessibility on the lock screen**: lock with Super + L, press a key; switch on all three and unlock with the on-screen keyboard (mouse and touch); lock again: they are still on. With a second monitor: the same there. On a touch screen: does KWin's own on-screen keyboard come up as well? With a contrast theme on the desktop, the lock screen is in high contrast the first time
- [ ] The **sign-in screen** and the **lock screen** are sharp, with sensible sizes (Plasma picks 125-150 % for a big 5K2K screen by itself; check what Settings > Display shows)
- [ ] At 125 % and 150 % (Settings > Display): the icons on the taskbar, in the start menu and in the system tray are sharp, not slightly blurred; BugOS's own apps (Settings, Files, Store) have sharp text and icons
- [ ] Settings > Display > **Advanced scaling** (Beta) at 150 %: with **Fix scaling for apps** on, an X11 app (`xterm`, an older game launcher) is sharp but may be small; off (after reopening the app) it is the right size but softer. `kreadconfig6 --file kdeglobals --group KScreen --key XwaylandClientsScale` shows true/false
- [ ] Same page, **Windows programs**: Automatic at 150 % makes Notepad++ (Wine) text the same size as BugOS's own; 100 % makes it small again (the next time it starts). `journalctl -t bugos-app-scaling` shows the LogPixels it set. On a laptop with a monitor of another size: open Notepad++ from Start with the lid open, then with the lid closed and only the monitor; its text is right both times, without opening Settings
- [ ] Settings > Apps > a Windows program > Advanced options > **High DPI scaling**: System versus Program on a program that looks blurry or tiny (needs Wine 10 or newer for System); write down which programs need which
- [ ] Time from switching on to the sign-in screen, and from signing in to a usable desktop (a phone's stopwatch is fine); `systemd-analyze blame | head -20` and `systemd-analyze critical-chain graphical.target` in a terminal, for the report

**Drives and Disks**
- [ ] A second drive with an old BugOS or Fedora on it: Files shows one entry, **Second drive (old system)** (no 'bugos', no /boot, no EFI part), with the hard disk or SSD icon
- [ ] **Open your old files** on it goes straight to the old home folder; copy something off it
- [ ] **Erase and use as extra storage…**: the question says what happens, asks for the administrator password, and afterwards the drive is called **Data**, you can put files on it, and it opens by itself after signing in again
- [ ] Put Documents on that drive (search Settings for **Locations**), restart and sign in: Documents in Files is still the folder on that drive (before the fix it was your home folder again)
- [ ] Check with `efibootmgr` that the computer starts from the BugOS drive; on a computer that starts from the old drive (or in BIOS mode), Erase says no
- [ ] Open **Disks** (start menu, or Files > This computer > Manage disks): both drives with the right model, size and health; the system drive has nothing you can change; **Full health report** asks for the password and shows the report
- [ ] Disks on a USB stick: format it as exFAT, NTFS and ext4 (each asks first), make a new partition in free space, delete it, rename, check and repair, safely remove
- [ ] An ext4 drive made by another system: Files and Disks offer **Make it mine**; afterwards you can make a folder on it
- [ ] A mounted rclone remote (OneDrive) and a network share under /mnt show up under Drives as **Cloud: OneDrive** and **Network: ...**

**Task Manager and help**
- [ ] With a browser and a game open: Task Manager > Details stays calm (Task Manager itself uses little) and **End task** works
- [ ] Task Manager opens in the advanced view (sidebar with every page); switching **Advanced** (top right) off shows the simple tabs, and Task Manager remembers it after closing
- [ ] Advanced > **Processes**: Apps, Background processes and BugOS parts as groups; sorting on Processor keeps the groups in place; the Disk column moves while you copy a big file; busy cells are darker
- [ ] Right-click a program: **End process tree** asks first and ends it with its children; on a BugOS part (Desktop, Windows) End task and End process tree are greyed out
- [ ] **Set priority** with two busy programs (for example two terminals with `yes > /dev/null` for every core): Low on one leaves the processor to the other, High gives it most, Normal makes them equal again, all without a password; the same for one of two programs in one terminal. A browser that you set to Low is still Low after it played a video
- [ ] **Open file location** opens Files with the program chosen (a Store app explains that it runs in its own box); **Go to details** and **Properties** show the same process
- [ ] Advanced > **Performance**: CPU (per-core toggle, base speed, cores, up time), Memory (composition bar), every disk with its model and SSD/HDD/NVMe, Wi-Fi/Ethernet send and receive, and the graphics card (AMD: load and video memory; Nvidia: through nvidia-smi). Graphs move smoothly and stay sharp at 125 %, 150 % and 200 %
- [ ] Advanced > **Services**: Stop and Start a harmless service of the computer (for example `cups`): the password window appears and the state changes; a BugOS or system service (sddm, pipewire, systemd-*) cannot be touched
- [ ] Advanced > **Details**: right-click the column header to add Command line or Threads; it is remembered
- [ ] Troubleshoot on a nearly full disk: the storage check says so, and **What takes up the most space** shows your biggest folders

**Contrast themes and screen readers** (Settings > Easier to see)
- [ ] **Contrast themes** (Beta): pick Aquatic, Desert, Dusk and Night sky in turn and press **Apply**: Settings, Files, the Store, a KDE app (Dolphin or KWrite), a GTK app (Firefox, LibreOffice) and the taskbar, Start, quick menu and notifications all change within a second or two, with outlined buttons and readable selected text
- [ ] With a contrast theme on: Settings > Appearance shows the theme pictures and True black disabled with "A Contrast theme is on…"; picking None + Apply gives back exactly the light or dark (and true black) you had before
- [ ] **Alt+Shift+PrtSc** (either Alt and Shift) turns the last contrast theme off and on again, from any app and from the desktop; it does not start the Snipping Tool
- [ ] Sign out and in with a contrast theme on: it stays on, and the first-login true black default does not undo it
- [ ] Windows programs (Wine) keep their light or dark colours under a contrast theme (known gap, not yet themed)
- [ ] Orca (Settings > Easier to see > Screen reader): Tab through Settings, Files, the Store and Task Manager: every button, field, list and switch is read with a name, and the focus ring is visible; in the shell, the overview's window cards and close buttons and the compact notifications are read too

**Open with** (Files, Settings > Apps > Default apps, Flatpak apps)
- [ ] Install a second app for a type you already open (for example a second image viewer or PDF reader), then double-click such a file in Files: the **How do you want to open this file?** chooser appears once, with the new app marked "New"; **Just once** opens it without changing the default, the next open asks no more
- [ ] Right-click a file > **Open with** > **Choose another app**: the list shows every app for the type, **More apps** shows the rest, **Always** makes it the default (`xdg-mime query default <type>` and Settings > Apps > Default apps agree)
- [ ] **Look for an app in the Store** opens the Store searching for that file type
- [ ] A Flatpak app (Firefox: open a downloaded file; Flatseal or another app's "Open with") shows the same BugOS chooser through the portal; with the BugOS portal stopped, KDE's chooser appears instead
- [ ] Orca reads the chooser's title, every app in the list and the Always / Just once buttons

**Snap layouts** (Beta; Settings > Display and appearance > Multitasking)
- [ ] Rest the pointer on the maximize button of Files, Firefox and a KDE app: after half a second the panel shows under the button; a click on a half or a quarter puts that window there. Moving over the button, or a click, does not open it
- [ ] Win + Z opens it for the active window: arrow keys and Enter choose, Escape closes, a click outside closes it
- [ ] With two screens and scaling 150 %: the panel is on the screen of the window, next to its button; the switch in Settings turns it off at once

**Quick menu lists** (the arrows next to Wi-Fi, Bluetooth and the volume)
- [ ] Wi-Fi: the networks near you, strongest first; one click connects to a known or open one, a new secured one opens Settings with the question for its password; Disconnect works; an airplane-mode laptop shows no list
- [ ] Bluetooth: your devices with their battery; a click connects and disconnects headphones and a mouse
- [ ] Volume: pick another output, and turn one app (a browser with a video) down without the rest; the arrow keys move a slider in small steps
- [ ] VPN (Settings > Network and internet > VPN, Beta): import an OpenVPN and a WireGuard file, connect, disconnect, remove

**Desktop and taskbar**
- [ ] Right-click the desktop, an empty place of the taskbar, an app on it and a file on the desktop: each menu has icons and does what it says; F2, Delete, Ctrl+C, Ctrl+V and Enter work on the chosen files
- [ ] Settings > Home: after a few days "Often used" shows the pages that you open the most

**Snap Assist** (Beta; Settings > Display and appearance > Multitasking; best on a big screen and with two screens)
- [ ] Open Files, Firefox and a terminal. Drag Files to the left edge: when you let go, the right half shows a card for Firefox and the terminal with live pictures, Firefox (the one you used last) first and outlined. Click the terminal: it fills the right half and gets the keyboard
- [ ] Meta+Left on a window does the same as dragging; arrow keys move the outline, Enter picks, Escape closes it and the snapped window still has the keyboard (type in it at once)
- [ ] Drag a window to the top-left corner: the bottom-left quarter suggests windows first; pick one, then the whole right half suggests the rest; with every part full nothing shows
- [ ] A minimized window in the list comes back in the free half when you pick it; a window from the second screen moves to this screen's free half
- [ ] Click outside the cards: the assist goes; a click on another window also makes that window active (it then needs a second click to use, by design)
- [ ] A game or video in fullscreen on the other screen: snapping a window on this screen shows no assist and the game keeps running smoothly; also nothing while the overview (Meta+W) is open
- [ ] With only one window open, snapping it shows nothing; with Snap windows off, dragging to an edge does nothing and Meta+Left shows no assist; Show snap suggestions is then disabled with "Turn on Snap windows to use this."
- [ ] Show snap suggestions off: snapping works, no assist, at once (no sign-out); on again: it is back at once
- [ ] The taskbar and the snapped window look the same while the assist shows (no jump, no flicker when it opens or closes); light, dark and true black look right

**Firewall: high ports closed by default** (Settings > Privacy and security > Firewall)
- [ ] `firewall-cmd --zone=FedoraWorkstation --list-ports` shows no `1025-65535`; `--list-services` shows `bugos-steam`; Settings > Firewall lists "Steam (local network)" under the default rules
- [ ] Online games (HOI4, a Proton game with multiplayer), Steam downloads, Discord voice and the browser work as before
- [ ] Steam Remote Play to another device on your network, and Steam's "Local network game transfers" from another PC, still work
- [ ] Phone Link and Nearby sharing still find your phone (their own rule)
- [ ] An app that listens for connections (e.g. a game server) shows as Blocked under Apps listening for connections; Allow lets it in
- [ ] A zone you changed yourself before this update (in /etc/firewalld/zones) keeps your own rules

## Downloading BugOS Switch (for Windows)

- Go to **Actions**, then **Windows-overstap**, pick the latest green run and download **BugOS-Switch** at the bottom.
- Or make a version tag (like `v0.2`) and start **Windows-overstap** by hand on that tag. Then it shows up under **Releases** as a zip.

## Turning on the website

Go to **Settings**, then **Pages**, and set **Source** to **GitHub Actions**. Then start **Actions > website > Run workflow** (it does not run by itself on every change).

Found something strange? Open an **Issue** on GitHub, or just tell me in the chat.
