# BugOS Desktop: the shell as a package for Fedora KDE (Beta)

> Status: **plan only** (2026-12-18). Nothing here is built yet. The whole feature is **Beta** until the owner has run
> it on a real Fedora KDE install. Every claim below is based on the code in this repository; items marked *(verify)*
> still need a check on a Fedora KDE 44 VM.

## Goal

Offer the BugOS shell (`bugos-shell`), Settings, Files, Store and the other BugOS apps as an installable session on a
normal **Fedora KDE Plasma 6** install. At sign-in the user sees **BugOS** next to **Plasma**. Picking Plasma gives
plain, untouched Plasma. Later: **Arch / CachyOS** (AUR). Debian and Ubuntu come last.

What the package does **not** do: replace the BugOS image. Atomic updates, rollback, signed images, branding,
Plymouth, GRUB and the sign-in screen stay image-only.

## 1. Inventory: what the shell and apps depend on

Classes:

- **(a) Any Plasma 6 system.** Works as it is.
- **(b) Needs a package on Fedora KDE.** Works once the package is pulled in as `Requires:` or `Recommends:`.
- **(c) Tied to the BugOS image.** It depends on rpm-ostree or bootc, or on build-time edits to files from other
  packages, or it changes system policy. It has to be hidden, scoped to the BugOS session, or redone.

### 1.1 Runtime dependencies (from `Containerfile`, `shell/CMakeLists.txt`, QML imports and `build_files/packages.txt`)

| What uses it | Needs | Fedora package | Class |
|---|---|---|---|
| `bugos-shell` (C++) | Qt6 Core, Gui, Qml, Quick, DBus | `qt6-qtbase`, `qt6-qtdeclarative` | a |
| Taskbar on a layer, reserved space (`BUGOS_LAYERSHELL`) | layer-shell-qt ≥ 6.6 for per-screen layers | `layer-shell-qt` | a |
| Glass taskbar blur (`BUGOS_BLUR`, optional) | KF6 WindowSystem | `kf6-kwindowsystem` | a |
| Shell QML: `QtQuick.Shapes`, `QtQuick.Effects`, `Qt.labs.folderlistmodel` | Qt Declarative | `qt6-qtdeclarative` | a |
| Task list (`Takenlijst.qml`, `import org.kde.taskmanager`) | libtaskmanager QML from plasma-workspace | `plasma-workspace` *(verify subpackage)* | a |
| `org.kde.kirigami` (shell, plasmoids) | Kirigami | `kf6-kirigami` | a |
| Live window previews (`LiveThumbnail.qml`, `org.kde.pipewire`) | kpipewire | `kpipewire` | a |
| Compositor, `org.kde.KWin`, `org_kde_plasma_window_management` (`X-KDE-Wayland-Interfaces` in `bugos-shell.desktop`) | KWin | `kwin` | a |
| Session start, `org.kde.LogoutPrompt` (`bugos-start-data --aan-uit`: `promptLogout`, `promptAll` ...), ksmserver, KSplash | plasma-workspace | `plasma-workspace` | a |
| Lock screen (`org.bugos.schil/contents/lockscreen/LockScreen.qml`, via `PLASMA_DEFAULT_SHELL`) | kscreenlocker greeter | `kscreenlocker` | a |
| Win+P, Display (`kscreen-doctor`, `org.kde.kscreen.osdService`) | libkscreen, kscreen | `libkscreen`, `kscreen` *(verify names)* | a |
| Global shortcuts (`org.kde.kglobalaccel`, Meta opens Start) | kglobalaccel in KWin | `kwin` | a |
| System tray (`org.kde.StatusNotifierWatcher`, dbusmenu) | the shell itself, or kded | `kf6-kded` | a |
| `kwriteconfig6` / `kreadconfig6` (shell, Settings) | KConfig tools | `kf6-kconfig` | a |
| `qdbus6` (with a `gdbus` fallback in `bugos-start-data`) | Qt tools or GLib | `qt6-qttools` *(verify binary name)* or `glib2` | a |
| `kioclient` (shell) | KIO | `kf6-kio` | a |
| Window decoration `org.bugos.decoration.so` | built against KDecoration, KCoreAddons | `kdecoration`, `kf6-kcoreaddons` (exact version at build time) | b, **version-locked** |
| Overview effect `bugos_overview`, Alt+Tab `tabbox/bugos`, outline | KWin QML effect and tabbox API | `kwin` | b, **version-locked** |
| Logout screen `Logout.qml` | ksmserver-logout-greeter | `plasma-workspace` | b, **version-locked** |
| Python apps (167 modules in `usr/lib/bugos/python`) | PySide6 / shiboken6 | `python3-pyside6` | b |
| Notifications, drive notifier, Wi-Fi agent | python3-dbus, PyGObject | `python3-dbus`, `python3-gobject-base` | b |
| Password window (`bugos-wachtwoord --zelftest`) | Polkit typelibs | `polkit-libs`, `python3-gobject-base` | b |
| PDF reader | pypdf, poppler | `python3-pypdf`, `poppler-utils` | b |
| Archives (a 7z with a password) | 7-Zip | `7zip` | b |
| Thumbnails in Files | ffmpegthumbnailer, KDE image plugins | `ffmpegthumbnailer`, `kf6-kimageformats` | b |
| `notify-send` (fallback paths) | libnotify | `libnotify` | b |
| Phone Link, Nearby sharing (`bugos-phone-link.service`) | KDE Connect daemon, SFTP mounts | `kdeconnectd`, `kde-connect`, `fuse-sshfs` | b |
| Phones and cameras in Files | kio-fuse | `kio-fuse` | b |
| Style of KDE and Qt apps | Kvantum, Aurorae fallback | `kvantum`, `aurorae` | b |
| Settings > Advanced (KDE modules, `bugos_kde_modules`) | kcmshell6 | `kf6-kcmutils` | b |
| Store (Flathub) | Flatpak | `flatpak` | a (Fedora KDE ships it) |
| Fonts (`usr/share/fonts/bugos`: Inter, JetBrains Mono, Funnel Display) | bundled today | `rsms-inter-fonts`, `jetbrains-mono-fonts` *(verify)*; Funnel Display stays bundled | b |
| Cloud backup, backup, Store helpers | rclone, rsync, jq, skopeo | same names | b |
| Disks in Files | exfatprogs, dosfstools | same names | b |
| Text editor | KWrite | `kwrite` | b |
| `winetricks` question windows | kdialog | `kdialog` | b |

Optional features (each page already hides itself when its backend is missing, through `shown()`:
`bugos_settings_lighting.py`, `_headset.py`, `_controllers.py`, `_windows_vm.py`, `_console.py`, `_phone.py`,
`_family.py`, `_battery_usage.py`, `_permissions.py`):

| Feature | Needs | Fedora package | Class |
|---|---|---|---|
| Windows programs (`bugos-exe`) | Wine, Mono, winetricks | `wine`, `wine-mono`, `winetricks` (`build.sh` pins the stable Wine from the `fedora` repo) | b |
| Start as game (Proton) | umu-launcher | **not in Fedora**: zipapp pinned in `build.sh` | b, own build |
| Java apps (`bugos-jar`) | Java 25 | `java-25-openjdk` | b |
| Windows apps in a VM | KVM, libvirt, FreeRDP, OVMF, swtpm | `qemu-kvm`, `libvirt-daemon-kvm`, `libvirt-daemon-config-network`, `libvirt-client`, `virt-install`, `edk2-ovmf`, `swtpm-tools`, `xorriso`, `freerdp`, `virt-viewer` | b |
| Graphics card tuning | LACT daemon | `lact-headless` from COPR `ilyaz/LACT` (pinned RPM in `build.sh`) | b, third-party |
| Captures (`bugos-captures`) | gpu-screen-recorder | **not in Fedora**: built from a pinned tarball in the `captures` stage; needs a full ffmpeg (RPM Fusion) | b, own build |
| Gaming | GameMode, MangoHud, gamescope, Steam udev rules | `gamemode`, `mangohud`, `gamescope`, `steam-devices` *(verify repo: Fedora or RPM Fusion)* | b |
| Headset, Lighting | HeadsetControl, OpenRGB | `headsetcontrol`, `openrgb`, `openrgb-udev-rules` | b |
| External monitor brightness | ddcutil, i2c-dev | `ddcutil` + `60-bugos-ddc.rules`, `modules-load.d/bugos-ddc.conf` | b, system change |
| Fingerprint sign-in | fprintd | `fprintd`, `fprintd-pam` | b |
| Android apps | Waydroid | `waydroid` | b |
| Developer tools | Podman, Distrobox, git | `podman-docker`, `distrobox`, `git` | b |

### 1.2 Tied to the BugOS image (class c)

| Area | Where in the code | What it assumes | In the package |
|---|---|---|---|
| System updates | `usr/bin/bugos-updates` (`rpm-ostree upgrade`, `rollback`, `cleanup`, `status`), `bugos_update_progress.py`, `bugos_update_details.py`, `bugos_settings_systeem.py` (`UpdatesPagina`), `bugos-updatecheck`, `rpm-ostreed-automatic.*.d` drop-ins, `AutomaticUpdatePolicy=stage` in `build.sh` step 6 | rpm-ostree and a staged deployment | Redo on PackageKit (section 2.2). Rollback hidden |
| Driver image switch | `bugos_drivers.py` (`rpm-ostree rebase` to `bugos-nvidia`), Store `bugos-store` line ~5130 | Two BugOS images | Hidden; log why |
| Signed updates row | `bugos_config_meer.py` (`ostree-image-signed:`), `bugos-ondertekend`, `/etc/containers/policy.json` (`system.sh`) | cosign-signed images | Hidden |
| GPU overclock unlock | `usr/libexec/bugos-gpu-root` (`rpm-ostree kargs`) | rpm-ostree kernel arguments | Same feature on `grubby --update-kernel=ALL --args`, or hidden in phase 1 |
| Start-up menu (GRUB) | `usr/libexec/bugos-boot-menu`, `bugos-boot-menu.service`, `bugos-updates startup-menu` | bootupd's static `grub.cfg` | Hidden. Never touch GRUB on someone else's Fedora |
| Boot splash | `style.sh` (Plymouth theme `bugos`, initramfs rebuild) | image build | Not shipped |
| Branding | `system.sh` (os-release `ID=bugos`, `/etc/system-release`, logos over `fedora-logo.svg`, fastfetch, ujust, Welcome Center removed) | owns the OS | Not shipped. About this computer shows Fedora plus "BugOS Desktop <version>" |
| Sign-in screen | `sddm` theme `bugos`, `usr/lib/sddm/sddm.conf.d/50-bugos.conf`, `sddm.service.d/*`, `bugos-inlogscherm`, PAM edits in `style.sh` 4g | SDDM as the display manager (Fedora KDE 44 uses Plasma Login) | Not shipped. The session appears in whatever greeter is there |
| Console mode | `zz-bugos-console.desktop`, `usr/libexec/bugos-console` (writes `/etc/sddm.conf.d`), `sddm.service.d/60-bugos-console.conf` | SDDM autologin switching | Page hidden in phase 1 |
| Family (screen time) | `style.sh` 4h (pam_time and pam_echo in sign-in stacks), `/etc/security/bugos-family-time.conf`, `/etc/security/bugos-family-refused.txt`, `bugos-family.*` | PAM edits at build time | Hidden in phase 1; later an opt-in subpackage |
| Removed accounts | `usr/libexec/bugos-account-cleanup`, `bugos-account-cleanup.*` (deletes what is kept per login name: fingerprints, a child's limits) | fprintd's `/var/lib/fprint`, changes in `/etc/passwd` | Works on any Fedora; enabled with fingerprint sign-in |
| Fingerprint PAM | `build.sh` `>>> fingerprint` (`authselect enable-feature with-fingerprint`, `kde-fingerprint` PAM) | build-time PAM | Never run authselect in `%post`. Fedora's default profile *(verify)* already has `with-fingerprint`; rows that need it are hidden when it is missing |
| KDE parts removed | `build.sh` `kde-minder` (`rpm -e` of Kate, KHelpCenter, KInfoCenter, KRDP ...), Discover, Partition Manager, Xwayland Video Bridge, Store apps (Firefox, Okular, Gwenview ...) | owns the package set | Not removed. Hidden in the BugOS session only (section 2.1) |
| Edits to other packages' files | `style.sh`: renames `plasma.desktop` to "BugOS", overwrites `org.kde.plasma.desktop/contents/logout/Logout.qml`, patches `org.kde.desktopcontainment`, strips `X-KDE-Shortcuts` from Dolphin and Spectacle, `NoDisplay` edits, `/usr/bin/systemsettings` symlink to `bugos-systemsettings`; `build.sh` 5b deletes Dolphin's `FileManager1` D-Bus service | build time | Not allowed in an RPM (file conflicts, undone by the next KDE update). Moved into the session (section 2.1) |
| System-wide defaults | `/etc/xdg/kwinrc`, `kdeglobals` (look-and-feel, Kvantum, fonts, kiosk restrictions), `mimeapps.list`, `plasmanotifyrc`, `/etc/xdg-desktop-portal/kde-portals.conf` (FileChooser, AppChooser, Print to BugOS), `/etc/skel` | the whole machine is BugOS | Moved to a session-only config layer |
| Plasma unit overrides | `plasma-plasmashell.service.d/50-bugos-schil.conf`, `plasma-polkit-agent.service.d/50-bugos-wachtwoord.conf`, `drkonqi-coredump-launcher@.service.d/50-bugos.conf`, `graphical-session.target.d/50-bugos-game-mode.conf`, `flatpak-user-update.service.d` | every Plasma session is BugOS | Only in the BugOS session (section 2.1) |
| Session choice | `etc/xdg/plasma-workspace/env/bugos-schil.sh` (default "new"), `bugos-schil`, `bugos-sessie`, `z-bugos-klassiek.desktop` | BugOS is the default desktop | The BugOS session is a separate entry; "BugOS classic" is not shipped (plain Plasma is the way back) |
| Enabled units | `build.sh` step 6: `systemctl enable` and `systemctl --global enable` of about 20 units | image presets | A `bugos-session.target` for user units; system units ship disabled and are enabled by the feature that needs them (as `lactd` already is) |
| First boot | `bugos-first-boot.*` (default Flatpaks), `bugos-user-check`, `bugos-taal-standaard`, `bugos-hide-system-drives` | a fresh install of BugOS | Not shipped; Welcome in the BugOS session offers the apps |
| Firewall | `build.sh` removes `ssh` from `FedoraWorkstation.xml`; `bugos-firewall-root` reads `/usr/etc` | owns the zone, ostree layout | Zone left alone. `bugos-firewall-root` falls back to `/usr/lib/firewalld` *(verify)* |
| Polkit rules | `50-bugos-drives.rules`, `50-bugos-libvirt.rules` (admins with their password, kept a few minutes) | BugOS's security policy | Drives rule in the core package (needed by Files); libvirt rule only in the Windows-VM subpackage |
| `.rpm` / `.deb` double-click | `bugos-package` (Distrobox "boxes", because `/usr` is read-only) | immutable `/usr` | `.rpm` goes to PackageKit `InstallFiles`; `.deb` keeps the box |
| Build-time data | Store icons, `games-compat.json.gz`, vendor keys, Android icons, `changes.json` (`build.sh`, `system.sh`) | fetched while the image is built | Built in CI and shipped as data in the RPM (or fetched on first use, as already supported) |

## 2. What changes for a package

### 2.1 A real session instead of overriding plasmashell for everyone

Today every Plasma session on the machine is BugOS. A package must not do that. The plan:

1. **Session entry** `/usr/share/wayland-sessions/bugos.desktop`: `Name=BugOS`, `Exec=/usr/libexec/bugos-session`,
   `TryExec=/usr/bin/bugos-shell`, `DesktopNames=KDE`. Plasma Login and SDDM list it next to Plasma. Plasma's own
   `plasma.desktop` is not touched.
2. **`/usr/libexec/bugos-session`** (grows out of `bugos-sessie`): sets `BUGOS_SESSION=1`, `BUGOS_SCHIL=1`,
   `PLASMA_DEFAULT_SHELL=org.bugos.schil`, and prepends the BugOS layers:
   - `XDG_CONFIG_DIRS=/usr/share/bugos/session/config:$XDG_CONFIG_DIRS`: what is now in `/etc/xdg` (`kwinrc`,
     `kdeglobals` defaults and kiosk rules, `mimeapps.list`, `plasmanotifyrc`, `xdg-desktop-portal/portals.conf`).
     KWin, KConfig, xdg-desktop-portal and the MIME lookup all read `XDG_CONFIG_DIRS` *(verify for the portal)*.
   - `XDG_DATA_DIRS=/usr/share/bugos/session/data:$XDG_DATA_DIRS`: `.desktop` overrides with `NoDisplay=true` for the
     KDE apps BugOS hides, without `X-KDE-Shortcuts`, and the `systemsettings.desktop` that opens BugOS Settings. The
     first directory wins for the same desktop-file id.
   - It writes **runtime drop-ins** in `$XDG_RUNTIME_DIR/systemd/user/` for `plasma-plasmashell.service`
     (`bugos-schil-of-plasma`), `plasma-polkit-agent.service` and `drkonqi-coredump-launcher@.service`, then
     `systemctl --user daemon-reload`, then runs `startplasma-wayland`. Runtime drop-ins disappear at sign-out, so the
     next Plasma session is untouched. Fallback if that proves fragile: keep the `/usr/lib` drop-ins, whose wrappers
     already `exec` the KDE program unless `BUGOS_SCHIL=1`.
3. **`bugos-session.target`** (user): every BugOS user unit (`bugos-phone-link`, `bugos-game-watch`,
   `bugos-memory-log.timer`, `bugos-updatecheck.timer`, `bugos-steam-shortcuts`, ...) is `WantedBy=` it, and
   `bugos-shell` starts it. Nothing BugOS runs in a Plasma session. The XDG autostart entries in `etc/xdg/autostart`
   become units of this target, or get `OnlyShowIn=` if the session can carry its own desktop name *(verify: whether
   `startplasma` overwrites `XDG_CURRENT_DESKTOP`)*.
4. **Cleanup hook** `/etc/xdg/plasma-workspace/env/bugos-session.sh`: in a session without `BUGOS_SESSION=1` it unsets
   the BugOS variables in the systemd user manager. This replaces `bugos-schil.sh`, which picks BugOS by default.
5. **"Show in folder"** (`org.freedesktop.FileManager1`): Dolphin's D-Bus file stays. The BugOS session claims the name
   at start (`bugos-files --dbus`), so it wins there and Dolphin keeps it in Plasma.
6. **Logout screen**: ship `Logout.qml` inside the `org.bugos.schil` shell package (`contents/logout/`), so
   ksmserver loads it only in the BugOS session *(verify that the greeter follows `PLASMA_DEFAULT_SHELL`)*. Plasma's
   own file is not overwritten.

The image moves to the same mechanism: it marks `bugos.desktop` as its default session and keeps its build-time edits
on top. One code path for both is the main reason this is worth doing.

**Shared settings.** BugOS and Plasma on the same account share `~/.config`. A theme, font, wallpaper or title bar
picked in BugOS Settings also shows in Plasma. That is how GNOME and Plasma behave on one account too. See the open
questions.

### 2.2 Settings > Updates on a dnf system

One module, `bugos_platform.py`, answers "image or package" once (`rpm-ostree` present and `/run/ostree-booted`
exists). Every page asks it. Nothing else guesses.

| Row on an image (today) | On Fedora KDE with the package |
|---|---|
| Check for updates, Update now, progress (`bugos-updates nu`, `bugos-update-progress`) | PackageKit over D-Bus (`org.freedesktop.PackageKit`: refresh, get updates, download only), then an offline update on restart (`org.freedesktop.PackageKit.Offline.Trigger`). This is the path Discover uses on Fedora KDE, so both agree |
| Automatic updates (`bugos-updates auto|hand`, `rpm-ostreed-automatic.timer`) | Writes Discover's own setting (`UseUnattendedUpdates` in `PlasmaDiscoverUpdates`), so there is one switch and no second timer |
| App updates (Flatpak, `bugos-update-apps.timer`, `flatpak-user-update`) | Unchanged in logic. The system timer is not enabled by default; Discover's notifier already updates Flatpaks |
| Go back to the previous version (`rpm-ostree rollback`, `kan-terug`) | **Hidden.** Journal: `updates: rollback hidden: not an image-based system` |
| Update details (`rpm-ostree status`) | PackageKit transaction history (or `dnf5 history`) |
| What's new in your version (`changes.json`) | The BugOS Desktop release notes, shipped in the RPM |
| Start-up menu row (`bugos-updates startup-menu`) | **Hidden** |
| Signed updates (Privacy and security) | **Hidden** |
| Switch to BugOS for Nvidia (Drivers, Store) | **Hidden.** Fedora's own driver route (RPM Fusion) is outside BugOS |

The user-facing text stays standard: "Updates", "Restart to update", "Automatic updates". No dnf or PackageKit words
on screen; they go to the journal.

### 2.3 Pages and rows hidden in the package (phase 1)

Hidden, with the reason logged once to the journal (per CLAUDE.md, no greyed-out rows):

- Updates: rollback, start-up menu, signed updates, driver image switch (above).
- Sign-in options: the sign-in screen theme and SDDM switches; fingerprint rows that need `with-fingerprint` when
  Fedora's profile lacks it.
- Console mode (needs SDDM session switching).
- Family (needs PAM edits).
- Graphics card > overclock unlock (until it runs on `grubby`).
- Every optional feature whose package is not installed (already done through `shown()`).

Settings that affect each other (`bugos_settings_dependencies.py`) gain no new entries for this; a hidden row is not
listed.

## 3. Packaging for Fedora

### 3.1 Packages

| Package | Contents | Requires / Recommends |
|---|---|---|
| `bugos-desktop` | `bugos-shell`, `org.bugos.decoration.so`, shell QML, plasmoids, `org.bugos.schil` (lock and logout), KWin effect and tabbox, look-and-feel, icons, cursors, wallpapers, Kvantum and colour schemes, all `usr/bin/bugos-*` and `usr/libexec/bugos-*` that are not image-only, `usr/lib/bugos/python`, `usr/share/bugos` (minus brand and Plymouth), session entry, session config and data layers, `bugos-session.target` and user units, polkit actions, `50-bugos-drives.rules`, D-Bus services, portals | Requires the class (a) and (b) core rows in 1.1 at `>=` the Plasma version it was built against |
| `bugos-desktop-gaming` | game watch, Steam helpers, Captures (`gpu-screen-recorder`), LACT drop-in and `bugos-gpu-*` | `gamemode`, `mangohud`, `gamescope`; Recommends `lact-headless`, RPM Fusion `ffmpeg` |
| `bugos-desktop-windows` | `bugos-exe`, `bugos-windows-vm`, `umu-run`, `50-bugos-libvirt.rules` | `wine`, `wine-mono`, `winetricks`, libvirt set |
| `bugos-desktop-android` | `bugos-android*` | `waydroid` |
| `bugos-desktop-devices` | headset, lighting (`61-bugos-smbus.rules`, `bugos-lighting-root`, `org.bugos.lighting.policy`), DDC (`60-bugos-ddc.rules`, `modules-load.d`) | `headsetcontrol`, `openrgb`, `ddcutil` |

`bugos-desktop` Recommends the four extras, so a plain `dnf install bugos-desktop` gives the full experience and
`--setopt=install_weak_deps=False` gives the core.

**Image-only** (stay in `system_files`, never in an RPM): `build_files/system.sh` and the image parts of `style.sh`
and `build.sh`, `bugos-ondertekend`, `bugos-boot-menu`, `bugos-first-boot`, `bugos-user-check`, `bugos-taal-standaard`,
`bugos-hide-system-drives`, `bugos-inlogscherm*`, the SDDM theme and drop-ins, `rpm-ostreed-*.d`,
`systemd-remount-fs.service.d`, Plymouth, `/etc/skel`, `etc/pki/containers`, `z-bugos-klassiek.desktop`,
`bugos-schil.sh`, the firewalld zone edit, PAM edits.

Source layout: add a manifest `packaging/files.txt` that tags every path in `system_files` as `desktop`, `gaming`,
`windows`, `android`, `devices` or `image`. A test fails on any untagged path. The image keeps copying everything,
and the spec reads the same manifest. That keeps one tree, not two.

### 3.2 Spec and COPR

- One `packaging/fedora/bugos-desktop.spec`. `%build` runs the two CMake projects (`shell/`, `decoration/`) and
  `python3 -m compileall`. `%install` copies by the manifest. User units use `%systemd_user_post`; system units ship
  disabled. Build deps are the `-devel` packages already named in the `Containerfile` stages.
- `umu-run` and `gpu-screen-recorder`: separate small source packages in the same COPR (`umu-launcher`,
  `gpu-screen-recorder`), not bundled. COPR may already have maintained builds of both *(verify)*.
- **COPR project** `bugos/bugos-desktop` for `fedora-44-x86_64` and `fedora-45-x86_64`. SRPM via COPR's
  `make_srpm` method from this repository (`.copr/Makefile`). COPR signs the packages with its own key.
- The decoration and KWin QML are tied to the Plasma version: `Requires: kwin%{?_isa} = %{kwin_version_at_build}`
  is too strict for users. Use `>=` the major.minor of the build, and **rebuild in COPR whenever Fedora ships a new
  Plasma** (a scheduled CI job watches `kwin` in `updates` and `updates-testing`).
- Install: `sudo dnf copr enable bugos/bugos-desktop && sudo dnf install bugos-desktop`, sign out, pick **BugOS**.
  A Fedora Kinoite or Bazzite user can layer it (`rpm-ostree install`), but the supported path there is to switch to
  the BugOS image.

### 3.3 CI

New workflow `.github/workflows/desktop-package.yml`:

1. **Manifest check** (fast, every push): every file in `system_files` is tagged; no `desktop` file writes to
   `/etc/xdg`, `/etc/skel`, `/usr/share/applications/org.kde.*` or another package's path (`rpm -qf` in a Fedora
   KDE container).
2. **Build**: `mock` (or `rpmbuild` in `fedora:44`) for F44 and F45; `rpmlint` with a small allowlist.
3. **Install test** in a `fedora:44` container with `@kde-desktop-environment`: `dnf install ./bugos-desktop*.rpm`,
   then `rpm -V`, `dnf remove`, and check that nothing BugOS is left in the Plasma session files.
4. **Session smoke test**: `kwin_wayland --virtual` with the BugOS session environment, start `bugos-shell`, check it
   owns `org.kde.plasmashell` and `org.freedesktop.Notifications`, take one screenshot. Then the same with a plain
   Plasma environment and check that `plasmashell` is what runs.
5. The existing tests (`tools/test_*.py`, `tools/test_shell_dbus.sh`) already run without Plasma and run unchanged.
   New tests: `bugos_platform` image vs package, each hidden row logs its reason, Updates on a fake PackageKit (same
   style as the fake fprintd and fake lactd tests).
6. **On a tag**: `copr-cli build` with a COPR API token stored as a secret. **Weekly**: rebuild against
   `updates-testing` to catch a new Plasma early.

### 3.4 Arch and CachyOS (AUR), later

- Two PKGBUILDs: `bugos-desktop` (tagged releases) and `bugos-desktop-git`. Same manifest, same CMake builds.
- Dependencies by Arch names *(verify each)*: `qt6-declarative`, `layer-shell-qt`, `kwindowsystem`, `kirigami`,
  `kpipewire`, `plasma-workspace`, `kwin`, `kscreenlocker`, `libkscreen`, `kdeconnect`, `kio-fuse`, `pyside6`,
  `python-dbus`, `python-gobject`, `python-pypdf`, `kvantum`, `flatpak`; `umu-launcher`, `gpu-screen-recorder` and
  `lact` exist in the AUR or the CachyOS repos *(verify)*.
- Plasma is rolling there, often ahead of Fedora: the version-locked parts (decoration, KWin QML, lock and logout QML)
  break first on Arch. Ship them with a load check and a safe fallback (Breeze title bar, KDE's lock screen), and
  rebuild per Plasma release.
- Updates: Arch users expect `pacman`/`paru`; PackageKit on Arch is not recommended. The Updates page shows only app
  (Flatpak) updates and hides system updates with a journal line. CachyOS ships its own gaming defaults (its kernel,
  `ananicy-cpp`, game tweaks): Game mode must check for them before changing the same knobs.
- Bazzite and CachyOS both run KWin, so the shell itself fits both; Bazzite is an image, so it is served by the BugOS
  image, not by this package.

### 3.5 Why Debian and Ubuntu come last

Plasma 6 arrived late there (Debian 13, Kubuntu 25.04+), and stable releases stay on one Plasma version for years,
behind Fedora. Every version-locked part would need a second compatibility track. Package names and splits differ
(PySide6 is split per Qt module), there is no PackageKit-offline habit on Kubuntu, and a PPA or OBS build adds a third
pipeline. Revisit when Fedora and Arch are stable and someone asks for it.

## 4. Phases

Effort in working weeks for one developer, rough.

| Phase | What | Effort | Done when |
|---|---|---|---|
| 0. Checks on a VM | Fedora KDE 44 VM: does `startplasma` keep `XDG_CURRENT_DESKTOP`; do KWin and xdg-desktop-portal read the session `XDG_CONFIG_DIRS`; do runtime drop-ins apply; does the logout greeter load from `org.bugos.schil`; does Plasma Login list `bugos.desktop` | 1 | Each *(verify)* in this document is answered |
| 1. Session isolation (also in the image) | `bugos-session`, session config and data layers, runtime drop-ins, `bugos-session.target`, cleanup hook, `bugos_platform.py`, the path manifest and its test; the image switches to the same session | 2 to 3 | The image still passes `tools/test_image.sh`; plain Plasma on the image is plain Plasma |
| 2. RPM and COPR | Spec, subpackages, `umu-launcher` and `gpu-screen-recorder` packages, COPR project, CI steps 1 to 4 | 1 to 2 | `dnf install bugos-desktop` on a clean Fedora KDE gives a working BugOS session |
| 3. Package mode in the apps | Updates on PackageKit, hidden rows with journal lines, `.rpm` through PackageKit, About this computer, Store "part of the system" logic on dnf, `bugos-firewall-root` and `bugos-gpu-root` fallbacks | 2 to 3 | Every page opens on Fedora KDE; nothing calls rpm-ostree |
| 4. Beta on real hardware | Owner installs it on a real Fedora KDE machine; fix what shows up; release notes; Beta label stays | 2 (calendar) | Owner confirms |
| 5. Arch / CachyOS | PKGBUILDs, dependency names, update page without system updates, CachyOS gaming overlap | 2 to 3 | AUR package works on CachyOS KDE |
| 6. Debian / Ubuntu | Not planned | n/a | n/a |

Fedora beta: about **8 to 11 weeks**. Arch adds about 2 to 3.

## 5. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| **Plasma version coupling.** Decoration plugin (KDecoration ABI), KWin effect and tabbox QML, lock screen and logout QML, `org.kde.taskmanager`. The image pins its base; Fedora updates Plasma within a release | A Plasma update can break the title bar, Alt+Tab or the lock screen until a rebuild | Rebuild on every Plasma update (scheduled CI), `>=` version requirements, a load check with KDE's own fallback for each part (the lock screen already falls back to kscreenlocker's own screen) |
| **Leaking into Plasma.** A global file left in `/etc/xdg` or `/usr/lib/systemd/user/*.d` changes every user's Plasma | Angry users, bad reviews, a hard uninstall | The manifest test in CI, the plain-Plasma smoke test, runtime drop-ins |
| **Shared `~/.config`** between BugOS and Plasma on one account | Theme and title bar chosen in BugOS show in Plasma | Accept and document, or keep BugOS-only choices in `~/.config/bugos` (owner decides) |
| **`XDG_CURRENT_DESKTOP` stays `KDE`** | `OnlyShowIn=`, desktop-specific `portals.conf` and `mimeapps.list` cannot tell the sessions apart | Use `BUGOS_SESSION=1` and `XDG_CONFIG_DIRS` instead (phase 0 decides) |
| **Codecs.** Captures needs a full ffmpeg; plain Fedora has `ffmpeg-free` | Recording fails or has no H.264/HEVC | Captures in the gaming subpackage; page hidden without a usable encoder, logged |
| **Two update front ends** (BugOS and Discover) | Confusing double notifications | Both drive PackageKit; BugOS writes Discover's own unattended-updates setting; the BugOS update check stays off while Discover's notifier is active |
| **Scope of security changes** (polkit rules without password, udev, modules-load) | A package that quietly relaxes security on someone's system | Only the drives rule in the core; the rest in opt-in subpackages with a clear description |
| **Support load** | Every Fedora KDE install is different (extra repos, other themes) | Beta label, F44 and F45 only, a bug-report button that attaches `bugos_report` output |

## 6. Open questions for the owner

1. Name: **BugOS Desktop** for the package and the sign-in entry "BugOS"?
2. Should the image move to the same session mechanism (recommended: one code path)?
3. RPM Fusion: required, recommended, or not at all? It decides Captures and some gaming parts.
4. First release scope: core only, or with gaming, Windows apps, Android and devices?
5. Shared settings with Plasma on one account: accept, or keep BugOS look choices separate?
6. Updates: BugOS's Updates page drives PackageKit and Discover stays installed (hidden in the BugOS session), as
   proposed. Or hand off fully to Discover?
7. Family and Console mode on Fedora: worth an opt-in later, or image-only for good?
8. Supported versions: current and next Fedora only (now F44 and F45)?
9. Bazzite, Kinoite and Aurora users: point them only to the BugOS image, or also allow `rpm-ostree install` of the
   COPR package?
10. Who owns the COPR project and the AUR account (a BugOS organisation account rather than a personal one)?
