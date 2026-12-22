# Game mode

Game mode is one switch (Settings > Gaming and coding, the quick menu, or "Game mode on/off" in the start menu). It
is `bugos-game-mode aan|uit|wissel|status`. This page is for the people who work on it.

## What it does

| While game mode is on | How | Back afterwards |
|---|---|---|
| Full power | power profile `performance` (power-profiles-daemon / tuned-ppd) | the profile from before, unless someone else still plays |
| Notifications quiet | Do not disturb (`plasmanotifyrc [DoNotDisturb] Until`) | your own Do not disturb as it was |
| ...but calls get through (a setting, on by default) | `[DoNotDisturb] BugOSAllowCalls=true` (or `false` with Let calls through off): the BugOS shell shows a notification with the category `call.incoming` | the key is removed |
| Performance overlay in games | MangoHud, see [Performance overlay](#performance-overlay) | hidden |
| Updates and backups wait | see [Pauses](#pauses) | exactly what was paused starts again |
| File indexing waits | Baloo suspended over D-Bus (`org.kde.baloo /scheduler suspend`), only when its `state` property (read with `org.freedesktop.DBus.Properties.Get`; `state` is a property, not a method) says it is not suspended yet | resumed, unless you had suspended it yourself; a state that cannot be read is left alone |
| Night Light off | KWin's own inhibit (`org.kde.KWin.NightLight.inhibit` on `/org/kde/KWin/NightLight`) | ends with the helper |
| Screen stays on, no sleep by itself | `org.freedesktop.ScreenSaver.Inhibit`, `org.freedesktop.PowerManagement.Inhibit.Inhibit`, and a logind `idle` block inhibitor named `BugOS game mode` | ends with the helper |

Night Light matters for more than colour: in KWin 6.8 it makes every frame go through the compositor (no direct
scanout, KDE bug 530155).

A sleep that you ask for yourself still works: closing the laptop, the power button and Start > Sleep. That is why the logind
inhibitor is for `idle` only. While anything blocks `sleep`, systemd-logind refuses every request to sleep, also from the
person who holds the block, and a laptop that you put in a bag with a game open stays on.

## The helper

`bugos-game-mode aan` starts the user service `bugos-game-mode-helper.service`, and `uit` stops it.

- `ExecStartPre=bugos-game-mode pause` pauses what runs now and writes what it paused to
  `~/.config/bugos/game-mode-paused`. Each line is `<kind>\t<unit>`. What could not be paused is not on the list,
  because Settings shows the list as what waits right now.
- `ExecStart=/usr/libexec/bugos-game-mode-helper` is a small PySide6 program that holds the inhibits. Each one belongs
  to its D-Bus connection or, for logind, to its child `systemd-inhibit`. When the process ends for any reason,
  KWin, PowerDevil and logind drop them by themselves. If KWin restarts, the helper asks again.
- `ExecStopPost=bugos-game-mode restore` brings back exactly what is in the state file. It runs on `uit`, on a
  crash, on logout (`PartOf=graphical-session.target`) and after `RuntimeMaxSec=12h`.
- If the user manager is already shutting down, a timer or service cannot be started again. It then stays in the state
  file, and at the next login `bugos-game-mode-restore.service` restores it. That unit is pulled in by
  `graphical-session.target.d/50-bugos-game-mode.conf`, so it does not need to be enabled.

Game mode itself (full power, Do not disturb, the performance overlay) stays on across a logout, as before. The pauses do
not: they end with the session in which you turned game mode on. At the next login, `restore-at-login` first brings
back what the old session paused, and then, when game mode is still on, starts the helper again for the new session
(its `ExecStartPre` pauses again, for this session only). So what Settings and the quick menu show ("on") is also
what is held. If you turn game mode "on" again while it is already on, the helper starts again too.

After a crash of the helper or the 12-hour limit, game mode stays on (full power, Do not disturb) but the pauses and
the Night Light and screen inhibits have ended, on purpose for the 12-hour limit (updates). Turning game mode off and
on again arms it again.

## Pauses

Security updates must never stay paused. Everything below is paused for one session, at most 12 hours, and is
always restored.

- **User timers**: `bugos-updatecheck.timer`, `bugos-update-doosjes.timer`, `flatpak-user-update.timer` and
  `bugos-cloud-backup.timer`.
  - Only the ones that are running are stopped. They are not disabled.
  - Afterwards a timer starts again only if it is still enabled. If you turned off cloud backup during the game, it
    stays off.
  - They are all `Persistent=true`, so a daily run that fell inside game mode happens right afterwards.
- **User services**: `bugos-update-doosjes.service`, `flatpak-user-update.service` and `bugos-cloud-backup.service`.
  - One that is busy, that waits for a connection or that waits to try again (`Restart=on-failure`) is stopped and
    started again afterwards (kind `restart`). Its own `ExecCondition` still decides whether it may run.
  - Not frozen (`systemctl --user freeze`): these are oneshot services, and systemd refuses to freeze one that works
    ("Unit has a pending job"), so the download would go on. `bugos-update-doosjes.service` also holds the direct-apps
    lock for its whole download, and the Store's install and remove of direct apps wait for that lock.
  - Stopping them halfway does no harm. The cloud backup skips the files that are there already. Flatpak keeps the old
    version of an app until the new one is complete, and what it has downloaded. A direct app that was cut off is
    downloaded again.
- **System-wide updates**: `rpm-ostreed-automatic.service` (the system image, policy `stage`) and
  `bugos-update-apps.service` (Flatpak apps).
  - These belong to the whole computer, so a user cannot stop them. Instead they wait by themselves: the drop-in
    `60-bugos-game-mode.conf` adds `ExecCondition=/usr/libexec/bugos-game-mode-wait`.
  - It waits while logind holds a block inhibitor named `BugOS game mode` for an account with uid 1000 or higher.
    Only a running helper holds one, so a file left behind cannot fool it.
  - It never skips an update. It waits at most 12 hours, then the update runs anyway.
  - An update that had already started before game mode finishes as usual.

## Calls during Do not disturb

The BugOS shell (`shell/src/meldingen.cpp`) already lets through two kinds of notification during Do not disturb:
critical ones (`urgency` 2, or portal priority `urgent`), and apps that may show during Do not disturb
(`ShowPopupsInDndMode`). Game mode adds one narrow exception: an **incoming call**, which is a notification with the
category `call.incoming` (the `category` hint of org.freedesktop.Notifications, or the `category` of the notification
portal version 2).

- While game mode is on, `[DoNotDisturb] BugOSAllowCalls` (true or false, from Let calls through) decides. Without
  game mode, Settings > Notifications > Priority notifications > Incoming calls (`BugOSPriorityCalls`, on by default)
  decides. Never while notifications are held back for screen sharing.
- It is a setting: "Let calls through" under Game mode in Settings, `bugos-game-mode calls aan|uit|status`. It is on
  by default; turning it off writes `~/.config/bugos/game-mode-no-calls`. Changing it while game mode is on applies
  at once.
- A missed or ended call, or a chat message, stays quiet.
- Discord sends its calls without a category. The shell counts a notification from Discord (desktop entry
  `com.discordapp.Discord` or `discord`, or the app name Discord) whose title or text says it is calling as
  `call.incoming` (`MeldingRegels::effectiveCategory`); its chat messages stay quiet. Reminders from KDE's calendar
  (`kalendarac`) count as `alarm.ringing` and follow Priority notifications > Reminders.

## GameMode (Feral)

`gamemode` 1.8 is in the image (`packages.txt`). Its daemon `gamemoded` starts on demand over D-Bus
(`com.feralinteractive.GameMode`). The GameMode portal of xdg-desktop-portal (`org.freedesktop.portal.GameMode`) is
how a Flatpak game, or Steam from Flathub, reaches it. Use `gamemoderun %command%` in Steam, or a game that asks for
it itself.

BugOS leaves its configuration alone (`/usr/share/gamemode/gamemode.ini`). In particular it does not force core
pinning or parking: GameMode only detects them on 7900X3D/7950X3D and hybrid Intel CPUs, and on a 5900X they gain
nothing. BugOS game mode and GameMode are independent. Either can be on without the other.

## bugos-scope

Use it in Steam as a launch option: `bugos-scope -- %command%`. It reads the current screen from `kscreen-doctor -j`
(the same data as Settings > Display). That gives the resolution and refresh rate of the current mode, `hdr`, and
`vrrPolicy` (Always or Automatic means VRR). On a screen turned a quarter, width and height swap. With that it runs
gamescope nested:

    gamescope -W 5120 -H 2160 -r 165 [-w 3440 -h 1440 -F fsr] [--adaptive-sync] [--hdr-enabled] -f -- <game>

- Render lower with `--render 3440x1440`, `--render 67%`, or a preset: `quality`, `balanced`, `performance` or
  `ultra-performance` (FSR 1 ratios 1.5, 1.7, 2 and 3). The same goes in `BUGOS_SCOPE_RENDER`.
- Other settings: `--output DP-1`, `--hdr`/`--no-hdr`, `--vrr`/`--no-vrr` and `--fps N`. As environment variables:
  `BUGOS_SCOPE_OUTPUT`, `BUGOS_SCOPE_HDR=0/1`, `BUGOS_SCOPE_VRR=0/1`, `BUGOS_SCOPE_FPS`, plus `BUGOS_SCOPE_ARGS`
  for extra gamescope arguments (`-e` is never passed on, because it crashes a nested gamescope). A
  `BUGOS_SCOPE_ARGS` that cannot be split (an unbalanced quote) and a `BUGOS_SCOPE_RENDER` that is not a size are
  ignored with a warning on stderr, so they never keep a game from starting.
- Steam's overlay is in `LD_PRELOAD`. gamescope runs without it, and the game gets it back, so the overlay and Steam
  Input keep working (the ScopeBuddy fix).
- bugos-scope runs the game directly when gamescope is missing, when `BUGOS_SCOPE_OFF=1` or `--off` is set, or when
  it already runs inside gamescope.
- `--dry-run` prints the command.
- **Steam from Flathub** (the BugOS default) cannot see `/usr/bin/bugos-scope` inside its sandbox. For it,
  `bugos-scope --steam-options` prints the launch options to paste instead, for example
  `gamescope -W 5120 -H 2160 -r 165 --adaptive-sync --hdr-enabled -f -- %command%`. This needs the Flathub
  extension `org.freedesktop.Platform.VulkanLayer.gamescope`, in the branch of Steam's own runtime
  (`flatpak info --show-runtime com.valvesoftware.Steam`, `org.freedesktop.Platform/x86_64/26.08` in 2026-12).
  BugOS does not install it on its own; Settings offers it (see below).
- Known issue: on a Radeon RX 9070 XT, a nested gamescope can fall back to SDR (gamescope #1967).

The flags are built in `system_files/usr/lib/bugos/python/bugos_scope.py` (no side effects) and tested in
`tools/test_gaming.py`.

## In Settings

Settings > Apps and gaming > Gaming and coding (`SpelenPagina` in `bugos_settings_systeem.py`; the logic without Qt is
in `bugos_game_settings.py`):

- **Game mode** and **Let calls through**: switches for `bugos-game-mode` and `bugos-game-mode calls`.
- **Turn on with games** (beta): `bugos-game-watch.service`, a user service (`/usr/libexec/bugos-game-watch`, logic in
  `bugos_game_profiles.py`), turns game mode on when a game starts and off about 8 seconds after it ends. A game is
  what the launchers mark: SteamAppId/SteamGameId (not Steam's own runtimes and Proton) and Steam's
  `app-steam-app<id>-<n>.scope`, Heroic's HEROIC_APP_NAME, Lutris' LUTRIS_GAME_UUID, umu-run's GAMEID (for a Windows
  game that BugOS starts itself: its folder in `~/Games`), and every client of gamemoded. One game is one entry, also
  when BugOS added it to Steam, with the title from the launcher's own lists; only without one does it get the name of
  its program, never that of a helper such as `legendary`. It wakes on the user manager's UnitNew/UnitRemoved and
  gamemoded's GameRegistered, and otherwise looks at `/proc` every 3 s while a launcher runs and every 30 s when not.
  Game mode you turned on yourself is left alone; turning it off during a game keeps it off for that game. Decisions
  go to the journal (`journalctl --user -u bugos-game-watch`).
- **Recent games** (beta): the last 8 games from `~/.config/bugos/game-profiles.json`, each with Options: Game mode
  Automatic (follows Turn on with games), Always on or Off, and HDR Default, On or Off (only with an HDR screen).
  HDR On or Off is applied through `bugos_display_hdr` (kscreen-doctor hdrAndWcg, as Display) when the game starts
  and put back when it ends, unless you changed HDR yourself meanwhile; not in Console mode, where gamescope decides.
  What the service changed is in `~/.config/bugos/game-session.json`, so it is put back after a crash or at the next
  sign-in, and a monitor that is off when the game ends (known by KWin's own name for it) once it is connected again.
- **Performance overlay** (Off, FPS, Basic, Detailed, Custom), **Position** and **Keyboard shortcut**: see
  [Performance overlay](#performance-overlay).
- **While you play**: what game mode holds off. With game mode on, it also lists what waits right now, read from
  `~/.config/bugos/game-mode-paused`.
- **HDR in games** and **Ready for anti-cheat?**: see `bugos_hdr_games.py` and `bugos_anticheat.py`. "Restart Steam"
  starts Steam in a scope of its own (`app-bugos-steam-*.scope`, like `bugos_steam_setup.own_scope`), not in
  Settings' scope. The anti-cheat check has seven points: Secure Boot, TPM 2.0, IOMMU (`/sys/class/iommu`), the
  kernel's signature, kernel lockdown (`/sys/kernel/security/lockdown`), unsigned drivers and home-made keys. A missing
  IOMMU or lockdown `none` is a warning, not a failure: no anti-cheat on Linux documents them as a requirement yet.
  With Secure Boot off and the Nvidia driver running without its key (the installer only adds that with Secure Boot on),
  the key comes first: Secure Boot and Only signed drivers then have **Add key**, the same as in Store > Drivers.
- **Games in gamescope** (only when Steam is installed):
  - **Game render size**: Screen, Quality, Balanced, Performance or Ultra performance. It writes
    `BUGOS_SCOPE_RENDER=<preset>` to `~/.config/environment.d/80-bugos-scope.conf` (and tells the systemd user
    manager), so `bugos-scope` uses it.
  - **Launch options for Steam**, with a Copy button: `bugos-scope -- %command%` for a Steam that sees `/usr/bin`,
    or for Steam from Flathub the gamescope line for the screen as it is now, with the render size in it.
  - **Gamescope for Steam**: shown for Steam from Flathub while the add-on is missing. Install runs
    `flatpak install --system -y flathub runtime/org.freedesktop.Platform.VulkanLayer.gamescope/<arch>/<branch>`,
    for the whole computer like the Store (the Flatpak polkit rule lets an administrator do that without a password).
    Without `--noninteractive`, like the Store: then polkit asks a family member who is not an administrator for an
    administrator's password, instead of failing without asking.

## Steam Big Picture

`bugos-steam-big-picture.desktop` runs `flatpak run com.valvesoftware.Steam -gamepadui steam://open/bigpicture`
with Steam's own icon. `-gamepadui` starts Steam in Big Picture. The `steam://` link switches a Steam that is already
open. The entry has `TryExec=/var/lib/flatpak/exports/bin/com.valvesoftware.Steam`, so it is only in the start menu
when Steam is installed for the whole computer, the way BugOS installs it. `bugos-start-data` honours `TryExec`, as
KDE's menus do. Its app cache (`~/.cache/bugos/startmenu-apps.json`) keeps each file's `TryExec` and checks that
program again on every run: installing Steam does not change the `.desktop` file, so the entry appears at once.

## Console mode (beta)

Console mode is a separate session: Steam's controller UI (`-gamepadui -steamos3 -steampal -steamdeck`) full screen in
gamescope, like Game Mode on SteamOS and Bazzite. Game mode (above) stays the desktop toggle; Console mode replaces the
desktop until you switch back. It is opt-in, labelled beta, and never the default session.

**Where it is**

- Settings > Apps and gaming > **Console mode** (`bugos_settings_console.py`, key `console-mode`; Gaming and coding has
  one row that opens it). A sub-page, like Windows 11's Gaming > Game Bar or Captures:
  - **Console mode** (Beta chip) with **Switch now**. The confirm dialog: "Switch to Console mode?" / "Open apps will
    close. Other displays turn off." / Switch and Cancel; Enter is Cancel.
  - **Display**: the output gamescope drives (`kscreen-doctor -j`, the primary one by default).
  - **Resolution**: the size gamescope drives it at. The display's native size (its preferred mode, marked
    "recommended", as on the Display page) by default, not the desktop's mode; another size only when picked here.
    gamescope gets `-W`/`-H` and no `-w`/`-h`, so games and Steam run at the output size: a 21:9 display stays 21:9.
  - **HDR** (Beta chip): off by default, only shown for a display that can do HDR (RDNA 4 colour bugs, gamescope
    #1967 and #2536).
  - **Start in Console mode**: off by default. An account that still signs in with a password is asked first ("This PC
    will sign in to Console mode without a password."); polkit asks for an administrator.
  - **Details**: one display only; no BugOS taskbar, notifications or desktop apps; only games in your Steam library;
    return with Steam > Power > Switch to Desktop.
  - One line instead of the rows when Console mode cannot run here: no Steam ("Install Steam to use Console mode.", with
    Store), the Plasma Login fallback ("Not available with this login screen."), no backend in the image, or the
    backend's own reason (`status --json`: `no-steam`, `login-screen`, `no-gamescope`). Nvidia adds "May stutter on
    Nvidia" and stays visible.
  - A switch that was queued but does not happen (an app stopped the sign-out, the one-shot could not be written):
    the backend shows a notification, and the page is usable again as soon as `status --json` says `switching: false`
    (at the latest after the backend's own 120 s). Cancel in a password prompt is not an error (pkexec 126/127).
- Start menu: **Console mode** (`bugos-console-mode.desktop`, Categories=Game) runs `bugos-settings --console-switch`:
  the same dialog without the Settings window. No quick menu tile.
- Sign-in screen: **BugOS Console mode** (`/usr/share/wayland-sessions/zz-bugos-console.desktop`). `zz-` sorts it last,
  so SDDM never picks it for a new user (`tools/test_sddm_thema.py`).

**How it works**

| Part | What it does |
|---|---|
| `/usr/libexec/bugos-console` | `status --json`, `switch console\|desktop` (exit 0 queued, 2 usage, 3 not available with one line on stdout), `autostart on\|off\|status`; and the internal `session`, `client`, `bridge`, `fallback`, `cleanup`, `active`. Journal tag `bugos-console`. |
| `/usr/libexec/bugos-console-root`, polkit `org.bugos.console.policy` | Writes `/etc/sddm.conf.d/zz-bugos-session.conf` (one-shot: `Relogin=true`, cleared by rewriting `Relogin=false`, because SDDM keeps a removed key's value) and `60-bugos-console.conf` (Start in Console mode). `session` needs no password for the active local session, `clear` (undo it) for any local session of that user, `autostart` needs an administrator. mtimes are never in the future, or SDDM stops reloading its config (Bazzite #6199). The way back goes to the desktop session that was left (`DESKTOP_SESSION`, kept in `~/.local/state/bugos-console/desktop-session`; BugOS classic too), when it is an installed session other than Console mode, else `plasma.desktop`. `sddm.service.d/60-bugos-console.conf` runs `bugos-console-root boot` before SDDM starts: a one-shot left from a power cut or a restart during a switch is cleared, so it never signs in without a password. SDDM's automatic sign-in (`sddm-autologin`, a `pam_exec` line from `build.sh`) runs `bugos-console-root autologin-used` as root: a switch to the desktop is used up at that sign-in, one to Console mode at its second (the retry after a failed start), whatever the user's own units do, so an account that masks `bugos-console-login.service` cannot keep the computer signing in to it after every sign-out. When that sign-in is refused (a child outside the allowed hours; `style.sh` 4h), `bugos-console-root autologin-refused` clears it. `bugos-login uit` (Sign-in options) also removes a user's `60-bugos-console.conf`; Sign-in options counts it as signing in automatically. One automatic sign-in per computer, the last choice counts: `autostart on` removes someone else's `50-bugos-login.conf`, `bugos-login aan` someone else's `60-bugos-console.conf`. |
| `bugos-console-switch@.service` | Runs the switch outside the session that ends: KDE's sign-out on the desktop (120 s, then the one-shot is removed and "Couldn't switch to Console mode" is shown), Steam's `-shutdown` then SIGTERM to gamescope in Console mode. |
| `/usr/share/gamescope-session-plus/`, `/usr/bin/gamescope-session-plus`, `/usr/bin/steamos-session-select` | ChimeraOS gamescope-session and gamescope-session-steam, vendored at pinned commits (MIT, NOTICE.md, sha256 in `UPSTREAM`). `sessions.d/bugos-steam` is BugOS's client config: `bugos-console client` as the client, the files Steam writes to in `$XDG_RUNTIME_DIR/bugos-console/shared`, HDR only with `ENABLE_GAMESCOPE_HDR=1`. The main script sources `~/.config/environment.d` after it, so `post_gamescope_start` sets those paths again and unsets `MANGOHUD` (the desktop performance overlay's `80-bugos-mangohud.conf` would otherwise take over Steam's overlay and draw it twice). |
| `~/.config/environment.d/10-gamescope-session.conf` | Written by Settings on every change, before every switch and before Start in Console mode: `OUTPUT_CONNECTOR`, `SCREEN_WIDTH`, `SCREEN_HEIGHT` (the native size unless Resolution picked another), `CUSTOM_REFRESH_RATES`, `ADAPTIVE_SYNC` (`1` with VRR, else empty: upstream tests `-n`, and systemd's environment.d generator never unsets a key that is left out), `BUGOS_CONSOLE_RESOLUTION` (empty: native; `WxH`: picked in Settings, kept only for that display), `ENABLE_GAMESCOPE_HDR`, `XKB_DEFAULT_LAYOUT`/`VARIANT` (kxkbrc, else localectl; the variant empty when there is none). When `kscreen-doctor` fails or times out, the saved display stays. Upstream's names, Bazzite's file name. Sourced as shell, so every value is checked first. |
| `/usr/lib/os-session-select` | Steam's Switch to Desktop words: `plasma`, `plasma-wayland`, `plasma-x11`, `plasma-*-persistent` and `desktop` go to the desktop, `gamescope` and `console` to Console mode; anything else is logged and ignored. |
| Flatpak bridge | Flathub Steam cannot start host programs (BugOS never grants `org.freedesktop.Flatpak`). `bugos-console client` shares only `$XDG_RUNTIME_DIR/bugos-console/shared` and puts its `bin` folder first on Steam's PATH; the `steamos-session-select` and `dbus-send` shims there write one word (`desktop`, `suspend`, `reboot`, `poweroff`) to `shared/request`, and `bugos-console-bridge.path` acts on it on the host. Every other `dbus-send` goes to the real program. The host's own state (`session-active`, `switching`) stays one level up, out of the sandbox's reach, and is written by rename; the shared folder is made new for every session and removed after it, and the request is read only when it is a plain file (never through a symlink or a pipe). |
| Fallback | No Steam or no gamescope, two sessions in a row that end within 20 s, or five in a row within a minute (counted per account; one that you ended yourself with Switch to Desktop, Restart or Shut down does not count): the next sign-in goes to the desktop and `bugos-console-desktop.service` shows "Console mode couldn't start" / "Console mode closed right after it started." with Details (the last journal lines name the cause). `bugos-console-login.service` clears a leftover one-shot at every desktop sign-in, so it cannot loop. Ctrl+Alt+F3 still gives a text console. |
| Display clean-up | After gamescope: SIGTERM, SIGKILL after 10 s, then `/usr/share/bugos/console/drm-reset.py` puts HDR_OUTPUT_METADATA, Colorspace, CTM, GAMMA_LUT, DEGAMMA_LUT, AMD_CRTC_REGAMMA_TF, COLOR_PIPELINE and AMD_PLANE_* back to their defaults (gamescope #2536), logging each change. |
| Screen time (Family) | gamescope has no lock screen and nothing here shows a desktop notification. `bugos-family-root tick` sees Console mode by logind's `Desktop` (`gamescope`). The warnings go through `bugos-console message`, which hands them to the Steam that runs (`-ifrunning steam://open_xdg_notification/...`, what SteamOS's `steam_notif_daemon` does), and the session ends 5 minutes after the limit (`bugos_family.CONSOLE_GRACE`) instead of locking. Family and Console mode in Settings both say so. |
| Updates | While Console mode is on (a logind block inhibitor with who="BugOS console mode"): `bugos-updatecheck` exits 75, `bugos-updates nu` says "Console mode is on. Update from the desktop.", and `bugos-game-mode-wait` holds rpm-ostreed-automatic and the app updates. |

Not added on purpose: InputPlumber, steamos-manager, powerbuttond, Decky. Phase 3 (not built, on hold until the owner
asks for it; the non-gaming waves go first): non-Steam games in Console mode, a Controllers page, a controller-friendly
shell overlay.

## Open, not built yet

What the gaming proposal asks for in phases 0 and 1 that is not done, so nobody thinks it is:

- **Phase 0, the owner's check**: phase 0 is only done once the Secure Boot chain has been checked on the owner's PC
  (Ryzen 9 5900X, Radeon RX 9070 XT). The owner still has to open Settings > Gaming and coding > "Ready for
  anti-cheat?" on that PC and see every point OK (or follow the advice on the row). Nothing in this work has run on
  real hardware yet; `docs/TESTING.md` lists the hand checks.
- **Phase 1, proposal section 4.3 item 9**: game mode turning on by itself when a Steam game or a umu game starts full
  screen, remembered per game, is not built. Game mode is still one switch.
- **HDR per game**: the per-game exception ("Game settings" dialog, proposal section 4.3 item 6) is not built; "HDR in
  games" is one setting for all games.
- **Discord calls**: not let through during Do not disturb (see above).
- **GameMode (Feral)**: documented only; BugOS does not configure it.

## Tests

- `bash tools/test_game_mode.sh`: on/off, the calls setting, the pauses and their restore with a systemd that remembers
  (the direct-apps update stopped, not frozen; Baloo's state read as a property), the logout and login path (the
  helper armed again when game mode is still on), no deadlock between `uit` and the helper's `ExecStopPost`, and the
  update wait.
- `python3 tools/test_settings_gaming.py`: the Settings rows above (calls, what waits, render size, launch options,
  the gamescope add-on), next to HDR in games and the anti-cheat check.
- `python3 tools/test_gaming.py`: bugos-scope, the helper on a private D-Bus with a fake KWin, screen saver and power
  management, and the start menu entry.
- `shell/test/meldingen_test.cpp` (through `tools/test_shell_dbus.sh`): calls during Do not disturb.
- `bash tools/test_console_mode.sh`: Console mode's backend with fake programs: the one-shot and autostart files, os-session-select's words, the Flatpak shims and bridge, the fallback after two short sessions, a message through Steam, the display reset, the update pause, the units (`systemd-analyze verify`) and shellcheck.
- `python3 tools/test_console_settings.py`: the Console mode page and Start menu entry, the environment file against upstream's option logic, and the contract with the real backend (reason words, exit 3).

## Performance overlay

The performance overlay is MangoHud's Vulkan layer, as in SteamOS (performance overlay levels) and the Windows Game
Bar performance widget. `bugos-game-mode overlay ...` owns it:

| Command | What it does |
|---|---|
| `overlay off\|fps\|basic\|detailed\|custom` | Stores the level in `~/.config/bugos/overlay` and writes the MangoHud keys. Prints `sign-in-needed` when this session does not load MangoHud yet. |
| `overlay position top-left\|top-right\|bottom-left\|bottom-right` | Stores the corner in `~/.config/bugos/overlay-position`. |
| `overlay toggle` | Shows or hides it now (the `Meta+Alt+F` shortcut, `bugos-performance-overlay.desktop`), with the Plasma OSD as feedback. |
| `overlay status`, `overlay position status` | Print the level and the corner. |
| `fps aan\|uit\|status` | Deprecated alias: `aan` is level `fps` when it was off, `uit` is `off`. |

- Keys per level (MangoHud option names): `fps` = `fps_only`; `basic` = `horizontal`, `hud_compact`, `fps`,
  `frametime`, `cpu_stats`, `gpu_stats`, `frame_timing=0`; `detailed` = `fps`, `frametime`, `frame_timing`,
  `cpu_stats`, `cpu_temp`, `gpu_stats`, `gpu_temp`, `gpu_power`, `ram`, `vram`, `gamemode`; `custom` = a copy of
  `~/.config/MangoHud/MangoHud.conf` (offered only when it exists). Every level gets `position=`, `toggle_hud=Shift_R+F12`,
  and `no_display` while hidden.
- The file is `~/.config/MangoHud/bugos.conf`, rewritten in place so MangoHud reloads it. The Steam Flatpak only gets
  `--filesystem=xdg-config/MangoHud:ro`; the old `~/.config/bugos/mangohud.conf` was invisible to Steam and Proton
  games. While a session still reads the old file, both are written; `restore-at-login` moves the next sign-in to the
  new file, and `bugos-theme` removes the old one once nothing reads it.
- Not off: `~/.config/environment.d/80-bugos-mangohud.conf` holds `MANGOHUD=1` and `MANGOHUD_CONFIGFILE=<bugos.conf>`,
  so the layer is in every Vulkan game from the next sign-in. Visible while game mode is on; the shortcut flips it at
  any time. Off removes the variables (a session that still loads the layer keeps the file, hidden).
- Journal: `journalctl -t bugos-game-mode`, one line per change, e.g. `overlay level=basic position=top-left
  file=/home/me/.config/MangoHud/bugos.conf visible=1 session_has_layer=1`, and `overlay toggle visible=0`.
- Not covered: native OpenGL games (`MANGOHUD=1` is Vulkan only). Proton games use DXVK/VKD3D, so they are.
- Tested in `tools/test_game_mode.sh` (keys, toggle, migration, journal), `tools/test_settings_gaming.py` (the rows)
  and `tools/test_sneltoetsen.py` (`Meta+Alt+F` is free and declared once).
